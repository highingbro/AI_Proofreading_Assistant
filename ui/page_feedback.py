"""反馈学习页：查看/重算当前生效的反馈规则，以及浏览、撤销原始拒绝记录。

规则平时由标准校对页"导出Excel成功后"自动重算（`ui/actions.py::regenerate_rules_after_export`），
这里的"重新生成规则"是手动补一次的入口。

英文界面下，规则与拒绝记录里 LLM 写的中文（规则、建议、AI 说明）显示 `core/translation.py`
补译并缓存的英文，问题类型走 `label()` 查表，原文保持中文。
"""

from __future__ import annotations

import logging

import streamlit as st

from core import feedback, feedback_rules, translation
from db.models import get_feedback, get_feedback_rules
from ui.i18n import current_lang, label, t

logger = logging.getLogger(__name__)

# 本次会话补译失败过：不再每次 rerun 都去等一次 LLM 超时，回退显示中文。switch_task 会清掉它，
# 浏览器刷新是新会话，也会重试。
_TRANSLATION_FAILED_KEY = "feedback_translation_failed"


def _ensure_english() -> None:
    """英文界面下补译还没有英文的规则与拒绝记录；没有待译的就不调用 LLM。"""
    if current_lang() != "en" or st.session_state.get(_TRANSLATION_FAILED_KEY):
        return
    if not translation.has_pending_feedback_translations():
        return
    with st.spinner(t("正在把规则和拒绝记录翻译成英文…")):
        try:
            translation.fill_feedback_translations()
        except Exception:  # noqa: BLE001 译文只是显示增强，任何失败都回退中文，不打崩页面
            logger.exception("反馈学习页补译失败")
            st.session_state[_TRANSLATION_FAILED_KEY] = True


def _shown(row: dict, field: str):
    """英文界面优先显示 `<field>_en` 译文缓存，没有就回退中文原文。"""
    if current_lang() == "en" and row.get(f"{field}_en"):
        return row[f"{field}_en"]
    return row[field]


def render_feedback_management():
    st.header(t("反馈学习"))
    _ensure_english()
    if current_lang() == "en" and st.session_state.get(_TRANSLATION_FAILED_KEY):
        st.caption(t("暂时无法翻译，以下显示中文原文。刷新页面可重试。"))

    st.subheader(t("当前生效的反馈规则"))
    st.caption(t("以下规则由历史拒绝记录经LLM语义总结得出，已注入校对提示词，AI校对时会主动规避这些模式。"))
    rules = get_feedback_rules()
    if not rules:
        st.info(t("暂无总结出的规则。"))
    else:
        for r in rules:
            st.write(f"- {_shown(r, 'rule_text')}")
    if st.button(t("重新生成规则")):
        try:
            feedback_rules.regenerate_rejection_rules()
        except Exception:
            logger.exception("反馈规则重新生成失败")
            st.error(t("规则重新生成失败，详见日志。"))
        st.rerun()

    st.divider()
    st.subheader(t("原始反馈记录"))
    rows = get_feedback()
    if not rows:
        st.info(t("暂无反馈学习记录。"))
        return

    for entry in rows:
        with st.container(border=True):
            st.write(
                t("[{issue_type}] 原文：{text}", issue_type=label(entry["issue_type"]), text=entry["original_text"])
            )
            st.write(t("建议：{text}", text=_shown(entry, "suggestion")))
            st.caption(
                t(
                    "AI说明：{reason} · 记录时间：{time}",
                    reason=_shown(entry, "reason") or t("（无）"),
                    time=entry["created_at"],
                )
            )
            if st.button(t("撤销此条反馈"), key=f"forget_feedback_{entry['feedback_id']}"):
                feedback.forget_feedback(entry["feedback_id"])
                st.rerun()
