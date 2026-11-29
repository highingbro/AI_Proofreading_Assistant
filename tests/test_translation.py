"""反馈规则与拒绝记录的英文显示译文（core/translation.py + ui/page_feedback.py）。

全部打桩 core.translation.chat_completion，不联网不耗额度。
"""

import json
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from core import translation
from core.llm_client import LLMCallError
from db import database
from db.models import (
    add_feedback,
    create_task,
    get_feedback,
    get_feedback_rules,
    replace_feedback_rules,
)
from ui import i18n

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test_app.db"
    database.init_db(path)
    return path


def _echo_english(system_prompt, user_content, **_kwargs):
    """假 LLM：把每段输入原样加上 "EN:" 前缀返回，条数与顺序和输入一致。"""
    return json.dumps(["EN:" + text for text in json.loads(user_content)], ensure_ascii=False)


def _seed(db_path):
    with_reason = add_feedback(
        issue_type="标点符号问题", original_text="第一条原文", suggestion="建议一",
        reason="依据一", db_path=db_path,
    )
    without_reason = add_feedback(
        issue_type="格式规范", original_text="第二条原文", suggestion="建议二",
        reason=None, db_path=db_path,
    )
    replace_feedback_rules(
        [{"rule_text": "规则一", "matched_feedback_ids": [1, 2, 3]}], db_path=db_path
    )
    return with_reason, without_reason


def _by_id(db_path):
    return {row["feedback_id"]: row for row in get_feedback(db_path=db_path)}


# ---------------------------------------------------------------------------
# translate_to_english
# ---------------------------------------------------------------------------

def test_translate_returns_one_english_text_per_input_in_order():
    with patch("core.translation.chat_completion", side_effect=_echo_english) as mock_llm:
        assert translation.translate_to_english(["甲", "乙"]) == ["EN:甲", "EN:乙"]
    mock_llm.assert_called_once()


def test_translate_empty_list_makes_no_call():
    with patch("core.translation.chat_completion") as mock_llm:
        assert translation.translate_to_english([]) == []
    mock_llm.assert_not_called()


@pytest.mark.parametrize(
    "reply",
    ['["only one"]', '["a", 2]', '["a", "  "]', "not json", '{"a": 1}'],
)
def test_translate_rejects_replies_that_do_not_line_up(reply):
    """条数、类型对不上或不是数组都整批作废——错位写进库比不翻更糟。"""
    with patch("core.translation.chat_completion", return_value=reply):
        with pytest.raises(translation.TranslationError):
            translation.translate_to_english(["甲", "乙"])


# ---------------------------------------------------------------------------
# fill_feedback_translations
# ---------------------------------------------------------------------------

def test_fill_translates_rules_suggestions_and_reasons_but_not_original_text(db_path):
    with_reason, without_reason = _seed(db_path)

    with patch("core.translation.chat_completion", side_effect=_echo_english) as mock_llm:
        translation.fill_feedback_translations(db_path=db_path)

    mock_llm.assert_called_once()  # 全部待译文本合成一次调用
    rows = _by_id(db_path)
    assert rows[with_reason]["suggestion_en"] == "EN:建议一"
    assert rows[with_reason]["reason_en"] == "EN:依据一"
    assert rows[without_reason]["suggestion_en"] == "EN:建议二"
    assert rows[without_reason]["reason_en"] is None  # 没有 AI 说明，不算待译
    assert rows[with_reason]["original_text"] == "第一条原文"
    assert get_feedback_rules(db_path=db_path)[0]["rule_text_en"] == "EN:规则一"
    # 中文原列不变——规则注入提示词、拒绝记录喂给总结都只读它
    assert get_feedback_rules(db_path=db_path)[0]["rule_text"] == "规则一"
    assert not translation.has_pending_feedback_translations(db_path=db_path)


def test_fill_is_cached_and_regenerated_rules_are_translated_again(db_path):
    _seed(db_path)
    with patch("core.translation.chat_completion", side_effect=_echo_english):
        translation.fill_feedback_translations(db_path=db_path)

    with patch("core.translation.chat_completion") as mock_llm:
        translation.fill_feedback_translations(db_path=db_path)
    mock_llm.assert_not_called()  # 已有译文，不再调用

    replace_feedback_rules(
        [{"rule_text": "新规则", "matched_feedback_ids": [1, 2, 3]}], db_path=db_path
    )
    assert translation.has_pending_feedback_translations(db_path=db_path)
    with patch("core.translation.chat_completion", side_effect=_echo_english) as mock_llm:
        translation.fill_feedback_translations(db_path=db_path)
    assert json.loads(mock_llm.call_args.args[1]) == ["新规则"]  # 只重翻新规则
    assert get_feedback_rules(db_path=db_path)[0]["rule_text_en"] == "EN:新规则"


def test_fill_writes_each_batch_and_keeps_earlier_batches_when_a_later_one_fails(db_path, monkeypatch):
    monkeypatch.setattr(config, "TRANSLATION_BATCH_SIZE", 2)
    ids = [
        add_feedback(issue_type="标点符号问题", original_text=f"原文{i}", suggestion=f"建议{i}", db_path=db_path)
        for i in range(4)
    ]
    replies = [_echo_english, LLMCallError("超时")]

    def flaky(system_prompt, user_content, **kwargs):
        step = replies.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(system_prompt, user_content)

    with patch("core.translation.chat_completion", side_effect=flaky):
        with pytest.raises(LLMCallError):
            translation.fill_feedback_translations(db_path=db_path)

    translated = [fid for fid, row in _by_id(db_path).items() if row["suggestion_en"]]
    assert len(translated) == 2  # 第一批已落库，第二批失败不连累它
    assert set(translated) <= set(ids)
    assert translation.has_pending_feedback_translations(db_path=db_path)


def test_init_db_adds_translation_columns_to_legacy_tables(tmp_path):
    legacy = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy))
    conn.execute(
        "CREATE TABLE feedback (feedback_id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
        " issue_type TEXT, original_text TEXT, suggestion TEXT, reason TEXT,"
        " source_issue_id INTEGER, source_record_id INTEGER)"
    )
    conn.execute(
        "CREATE TABLE feedback_rules (rule_id INTEGER PRIMARY KEY AUTOINCREMENT, rule_text TEXT NOT NULL,"
        " matched_feedback_ids TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO feedback (created_at, suggestion) VALUES ('2026-01-01', '旧建议')"
    )
    conn.commit()
    conn.close()

    database.init_db(legacy)
    database.init_db(legacy)  # 幂等

    conn = sqlite3.connect(str(legacy))
    feedback_cols = {row[1] for row in conn.execute("PRAGMA table_info(feedback)")}
    rule_cols = {row[1] for row in conn.execute("PRAGMA table_info(feedback_rules)")}
    old_row = conn.execute("SELECT suggestion, suggestion_en FROM feedback").fetchone()
    conn.close()
    assert {"suggestion_en", "reason_en"} <= feedback_cols
    assert "rule_text_en" in rule_cols
    assert old_row == ("旧建议", None)  # 旧数据保留，译文待补


# ---------------------------------------------------------------------------
# 反馈学习页（AppTest）
# ---------------------------------------------------------------------------

def _feedback_page(monkeypatch, db_path, lang):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(config, "DB_PATH", db_path)
    at = AppTest.from_file(APP_PATH)
    at.session_state["task_id"] = create_task("期刊A", db_path=db_path)
    at.session_state[i18n.LANG_KEY] = lang
    at.run()
    at.radio(key=i18n.lang_key("nav_page", lang)).set_value("反馈学习").run()
    return at


def _page_text(at):
    return "\n".join(m.value for m in at.markdown) + "\n".join(c.value for c in at.caption)


def test_feedback_page_in_english_shows_cached_translations(db_path, monkeypatch):
    _seed(db_path)
    with patch("core.translation.chat_completion", side_effect=_echo_english) as mock_llm:
        at = _feedback_page(monkeypatch, db_path, "en")

        assert not at.exception
        text = _page_text(at)
        assert "EN:规则一" in text
        assert "Suggestion: EN:建议一" in text
        assert "EN:依据一" in text
        assert "[Punctuation] Original: 第一条原文" in text  # 类型查表、原文不翻
        assert "[格式规范]" in text  # 不在十个维度里的类型名原样显示
        calls = mock_llm.call_count

        at.run()  # 再渲染一次：译文已缓存，不再调用
        assert mock_llm.call_count == calls


def test_feedback_page_in_chinese_never_translates(db_path, monkeypatch):
    _seed(db_path)
    with patch("core.translation.chat_completion") as mock_llm:
        at = _feedback_page(monkeypatch, db_path, "zh")

    assert not at.exception
    mock_llm.assert_not_called()
    text = _page_text(at)
    assert "规则一" in text and "EN:" not in text
    assert "[标点符号问题]" in text


def test_feedback_page_falls_back_to_chinese_when_translation_fails(db_path, monkeypatch):
    """翻译失败回退中文并提示一次；本次会话不再每次 rerun 都去等 LLM。"""
    _seed(db_path)
    with patch("core.translation.chat_completion", side_effect=LLMCallError("网络错误")) as mock_llm:
        at = _feedback_page(monkeypatch, db_path, "en")

        assert not at.exception
        text = _page_text(at)
        assert "规则一" in text and "Suggestion: 建议一" in text
        assert "Couldn't translate right now" in text
        calls = mock_llm.call_count

        at.run()
        assert mock_llm.call_count == calls
