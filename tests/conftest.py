"""全部测试共用的夹具。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config


@pytest.fixture(autouse=True)
def _ui_lang_zh(monkeypatch):
    """UI 冒烟测试按中文标签定位控件（如 `b.label == "开始校对"`），这里把默认界面语言
    固定成中文；英文路径与语言切换由 tests/test_ui_i18n.py 显式覆盖。"""
    monkeypatch.setattr(config, "UI_DEFAULT_LANG", "zh")
