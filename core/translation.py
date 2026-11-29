"""LLM 产出的自由文本的英文显示译文：反馈规则、拒绝记录里的建议与 AI 说明。

界面翻译（ui/i18n.py）是查表，只管得了事先知道的固定文案和固定取值（分层、状态、问题类型
等）；规则和建议是 LLM 每次现写的，没法提前进表，只能再请 LLM 翻一次。

译文只用于英文界面显示，存在各表的 `*_en` 列里当缓存。**中文原列仍是唯一真值**：规则注入
校对提示词、拒绝记录喂给规则总结、分类器认中文关键词，读的都只是中文列，所以加了译文不会
改变任何校对行为。

- 一批文本合成一次调用（JSON 数组进、等长 JSON 数组出）。返回条数对不上就整批作废、不写库：
  错位写进去就成了"这条建议配着另一条的译文"，比不翻更糟。
- 按 `config.TRANSLATION_BATCH_SIZE` 分批，每批成功即落库，后面的批失败不影响已完成的。
- 规则每次重新生成是整表替换（`db.models.replace_feedback_rules`），新行的 `rule_text_en`
  为空、rule_id 也是新的（AUTOINCREMENT 不复用），下次补译自然重翻——不会出现中文规则已经
  更新、英文还是旧的，旧译文也不可能挂到新规则上。
- 原文（`original_text`）不翻：那是稿子里的原话，编辑要拿它对照原稿找位置，理由同 Excel 导出。

`fill_feedback_translations()` 由英文界面的反馈学习页调用；失败（`LLMCallError` /
`TranslationError`）直接抛给调用方，由界面决定回退显示中文。
"""

from __future__ import annotations

import json
from pathlib import Path

import config
from core.llm_client import chat_completion
from core.proofreader.response_parser import _parse_json_array
from db.models import get_feedback, get_feedback_rules, set_translations

__all__ = [
    "TranslationError",
    "translate_to_english",
    "has_pending_feedback_translations",
    "fill_feedback_translations",
]

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompt" / "translate_system.md"


class TranslationError(ValueError):
    """LLM 返回的译文无法解析，或与输入条数/类型对不上。"""


def translate_to_english(texts: list[str]) -> list[str]:
    """一次 LLM 调用把 texts 逐条译成英文，返回等长列表。空列表不发起调用。"""
    if not texts:
        return []
    raw = chat_completion(
        _PROMPT_PATH.read_text(encoding="utf-8"), json.dumps(texts, ensure_ascii=False)
    )
    try:
        items = _parse_json_array(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        raise TranslationError(f"译文无法解析为JSON数组: {exc}") from exc
    if len(items) != len(texts):
        raise TranslationError(f"译文条数 {len(items)} 与输入 {len(texts)} 不一致")
    if not all(isinstance(item, str) and item.strip() for item in items):
        raise TranslationError("译文里有非字符串或空字符串")
    return [item.strip() for item in items]


def _pending(db_path=None) -> list[tuple[str, int, str]]:
    """还没有英文的 (译文列, 行id, 中文原文)。中文本身为空的（如没有 AI 说明）不算待译。"""
    jobs = [
        ("rule_text_en", rule["rule_id"], rule["rule_text"])
        for rule in get_feedback_rules(db_path=db_path)
        if rule["rule_text_en"] is None
    ]
    for row in get_feedback(db_path=db_path):
        for source, column in (("suggestion", "suggestion_en"), ("reason", "reason_en")):
            if row[source] and row[column] is None:
                jobs.append((column, row["feedback_id"], row[source]))
    return jobs


def has_pending_feedback_translations(db_path=None) -> bool:
    return bool(_pending(db_path))


def fill_feedback_translations(db_path=None) -> None:
    """补译反馈规则与拒绝记录里还没有英文的部分，按批调用 LLM、逐批落库。"""
    jobs = _pending(db_path)
    size = config.TRANSLATION_BATCH_SIZE
    for start in range(0, len(jobs), size):
        batch = jobs[start : start + size]
        english = translate_to_english([text for _, _, text in batch])
        set_translations(
            [(column, row_id, en) for (column, row_id, _), en in zip(batch, english)],
            db_path=db_path,
        )
