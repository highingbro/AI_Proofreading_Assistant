"""界面中英切换（ui/i18n.py）的测试。

其余 UI 冒烟测试由 tests/conftest.py 固定在中文下跑；英文默认值、切换后控件状态保留、
译文覆盖完整性都在这里覆盖。
"""

import ast
import re
import string
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from db import database
from db.models import create_task
from ui import i18n

APP_PATH = str(ROOT / "app.py")


def _t_literals():
    """ui/ 与 app.py 里所有 t("...") 调用的第一个参数（字符串字面量）。"""
    files = [ROOT / "app.py"] + sorted((ROOT / "ui").glob("*.py"))
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "t"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                yield path.name, node.args[0].value


def _fields(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


# ---------------------------------------------------------------------------
# 译文表完整性
# ---------------------------------------------------------------------------

def test_every_ui_text_has_english_with_matching_placeholders():
    """每条 t("...") 都要有译文，且占位符与中文原文一致——缺译文会静默回退中文，
    占位符对不上则会在英文模式下 KeyError。"""
    literals = list(_t_literals())
    assert len(literals) > 50  # 防扫描器失效后"零条=全部通过"

    missing = [(f, s) for f, s in literals if s not in i18n._EN]
    assert not missing
    mismatched = [(f, s) for f, s in literals if _fields(s) != _fields(i18n._EN[s])]
    assert not mismatched


def test_every_stored_value_shown_in_ui_has_english_label():
    values = (
        *config.LAYERS,
        *config.PRIORITIES,
        *config.TASK_STATUSES,
        *config.PROOFREAD_MODES,
        config.RECORD_TYPE_STANDARD,
        config.RECORD_TYPE_COMPARE,
        "待处理", "已采纳", "已拒绝",
        "历史记录", "反馈学习",
    )
    assert [v for v in values if v not in i18n._EN] == []


def test_every_issue_type_dimension_has_english_label():
    """问题类型的固定取值——校对规则的十个检查维度（从规则原文里读，规则改了这里跟着变）
    与原稿比对的三种差异——都要查得到英文。"""
    from core.comparer import _KIND_LABELS

    rules = (ROOT / "prompt" / "proofread_rules.md").read_text(encoding="utf-8")
    dimensions = re.findall(r"^\*\*\d+\.\s*(.+?)\*\*", rules, flags=re.M)
    assert len(dimensions) == 10
    values = (*dimensions, *_KIND_LABELS.values())
    assert [v for v in values if v not in i18n._EN] == []


# ---------------------------------------------------------------------------
# t / label / location
# ---------------------------------------------------------------------------

@pytest.fixture
def lang(monkeypatch):
    def _set(value):
        monkeypatch.setattr(i18n, "current_lang", lambda: value)
    return _set


def test_zh_returns_source_text_unchanged(lang):
    lang("zh")
    assert i18n.t("开始校对") == "开始校对"
    assert i18n.t("{layer}（{n}条）", layer="错误类", n=3) == "错误类（3条）"
    assert i18n.label(config.LAYER_DOUBTFUL) == config.LAYER_DOUBTFUL


def test_en_translates_and_formats(lang):
    lang("en")
    assert i18n.t("开始校对") == "Start proofreading"
    assert i18n.t("{layer}（{n}条）", layer=i18n.label(config.LAYER_CONFIRMED), n=3) == "Error (3)"


def test_unknown_text_falls_back_to_source(lang):
    lang("en")
    assert i18n.t("没有译文的文案") == "没有译文的文案"
    assert i18n.label("某个人名") == "某个人名"
    assert i18n.label(None) is None


@pytest.mark.parametrize(
    "source, expected",
    [
        ("第3页", "p. 3"),
        ("第3页左栏", "p. 3, left column"),
        ("第3页右栏", "p. 3, right column"),
        ("第3页第2栏", "p. 3, column 2"),
        ("第12页通栏", "p. 12, full width"),
        ("第5段", "para. 5"),
        ("(原稿)第5段", "(original) para. 5"),
    ],
)
def test_location_en(lang, source, expected):
    lang("en")
    assert i18n.location(source) == expected


def test_location_zh_and_empty_untouched(lang):
    lang("zh")
    assert i18n.location("第3页左栏") == "第3页左栏"
    lang("en")
    assert i18n.location(None) is None
    assert i18n.location("") == ""


# ---------------------------------------------------------------------------
# AppTest：默认英文、切换后状态保留
# ---------------------------------------------------------------------------

@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test_app.db"
    database.init_db(path)
    return path


def _app(monkeypatch, db_path, default_lang="en"):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "UI_DEFAULT_LANG", default_lang)
    return AppTest.from_file(APP_PATH)


def _nav(at, lang="en"):
    return at.radio(key=i18n.lang_key("nav_page", lang))


def _mode(at, lang="en"):
    return at.radio(key=i18n.lang_key("proofread_mode", lang))


def test_default_language_is_english(monkeypatch, db_path):
    at = _app(monkeypatch, db_path)
    at.run()

    assert not at.exception
    assert at.session_state[i18n.LANG_KEY] == "en"
    assert any(t.label == "Task name" for t in at.text_input)
    assert any(b.label == "Create and enter" for b in at.button)


def test_switching_language_keeps_current_page(monkeypatch, db_path):
    """导航用 remembered_choice：切换语言后仍停留在同一功能页，而不是被重置回"标准校对"。"""
    task_id = create_task("期刊A", db_path=db_path)
    at = _app(monkeypatch, db_path)
    at.session_state["task_id"] = task_id
    at.run()

    assert _nav(at).label == "Navigation"
    _nav(at).set_value("历史记录").run()
    assert at.header[0].value == "History"

    at.radio(key=i18n.LANG_KEY).set_value("zh").run()

    assert not at.exception
    assert _nav(at, "zh").value == "历史记录"
    assert _nav(at, "zh").label == "功能入口"
    assert at.header[0].value == "历史记录"


def test_switching_language_keeps_proofread_mode(monkeypatch, db_path):
    """校对模式用 remembered_choice：切语言后选中的模式不变，之后还能继续交互。"""
    task_id = create_task("期刊A", db_path=db_path)
    at = _app(monkeypatch, db_path)
    at.session_state["task_id"] = task_id
    at.run()

    assert _mode(at).options == ["Deep", "Lite"]
    _mode(at).set_value(config.PROOFREAD_MODE_SIMPLIFIED).run()

    at.radio(key=i18n.LANG_KEY).set_value("zh").run()
    assert _mode(at, "zh").value == config.PROOFREAD_MODE_SIMPLIFIED
    assert _mode(at, "zh").options == list(config.PROOFREAD_MODES)

    at.radio(key=i18n.LANG_KEY).set_value("en").run()
    assert not at.exception
    assert _mode(at).value == config.PROOFREAD_MODE_SIMPLIFIED

    _mode(at).set_value(config.PROOFREAD_MODE_DEEP).run()
    assert _mode(at).value == config.PROOFREAD_MODE_DEEP


def test_task_status_survives_language_round_trip(monkeypatch, db_path):
    """来回切语言后任务状态仍是"激活"，且状态下拉在两种语言下是两个不同的 widget key。

    浏览器回传的是显示文字，key 不随语言变的话，切语言后旧语言的文字在新选项里查不到，
    Streamlit 把它原样当返回值——任务状态下拉曾因此把 "Active" 写进库，任务从"激活"
    筛选里消失。这一层只在真实浏览器里复现得出（AppTest 回传的不是浏览器那份显示文字），
    所以这里按 lang_key 取控件，锁住"key 随语言变"这条约束本身。
    """
    task_id = create_task("期刊A", db_path=db_path)
    at = _app(monkeypatch, db_path)
    at.run()

    for lang in ("zh", "en"):
        at.radio(key=i18n.LANG_KEY).set_value(lang).run()
        assert not at.exception
        status = at.selectbox(key=i18n.lang_key(f"task_status_{task_id}", lang))
        assert status.value == config.TASK_STATUS_ACTIVE

    from db.models import get_task
    assert get_task(task_id, db_path=db_path)["status"] == config.TASK_STATUS_ACTIVE


def test_switching_task_keeps_language(monkeypatch, db_path):
    """界面语言是使用者偏好，不属于任务——切换任务时不该被一并清掉。默认值是英文，
    所以若语言被清掉，下面的中文断言会失败。"""
    task_id = create_task("期刊A", db_path=db_path)
    at = _app(monkeypatch, db_path)
    at.session_state["task_id"] = task_id
    at.run()
    at.radio(key=i18n.LANG_KEY).set_value("zh").run()

    next(b for b in at.button if b.label == "切换任务").click().run()

    assert "task_id" not in at.session_state
    assert at.session_state[i18n.LANG_KEY] == "zh"
    assert any(t.label == "任务名称" for t in at.text_input)
