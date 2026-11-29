"""界面文案的中英切换——只管展示层，不碰数据。

两条边界：

1. 只翻译界面文案和数据值的**显示**。库里存的、代码里比较的仍是中文原值（`config.LAYER_*`、
   任务状态、"已采纳"等），单选/下拉一律"选项值不变、`format_func` 只换显示"——改成英文值
   会让旧数据对不上、按值比较的逻辑全部失效。
2. LLM 产出的内容（原文、建议、归层依据、追问回答）和 `core/` 生成的提示信息不翻译：
   `core/classifier` 靠中文关键词识别 LLM 输出（"存疑"前缀、风格/版式错乱关键词等），
   让 LLM 改说英文会让这些过滤悄悄失效。唯一例外是反馈学习页的规则与拒绝记录：那里
   显示的是 `core/translation.py` 另请 LLM 翻好、缓存在 `*_en` 列里的英文，中文原列不动。
   本模块只能查表，翻不了这类每次现写的自由文本。

以中文原文作 key：中文模式下 `t()` 原样返回，缺译文时回退中文而不是报错；
`tests/test_ui_i18n.py` 扫描 ui/ 与 app.py 里每个 `t("...")` 字面量，保证都有译文、占位符一致。

**凡是切语言后要保持选择的控件都必须带 key**：带 key 的控件换了标签仍保留状态，不带 key
的会被当成新控件重置（Streamlit 1.60 实测）——上传框不带 key 则一切语言已选文件就丢了。

**但选项显示文字随语言变化的单选/下拉不能只带固定 key**：浏览器回传的是选项的显示文字，
切语言后旧语言的文字在新选项里查不到，Streamlit 会把这串文字原样当返回值交出来（不是
选项常量）。任务状态下拉因此曾把 "Active" 写进库，任务从"激活"筛选里消失。这类控件一律
用 `lang_key()` 让 key 带上语言——切语言就是一个全新控件，回传值只可能是当前选项之一；
要跨语言保持选择的（导航、校对模式）用 `remembered_choice()`，选中值另存一份语言无关的。
"""

from __future__ import annotations

import re

import streamlit as st

import config

LANG_KEY = "ui_lang"
_LANG_NAMES = {"en": "English", "zh": "中文"}
LANGS = tuple(_LANG_NAMES)

_EN = {
    # ---- 数据值（只用于显示，存储与比较仍用中文原值）
    config.LAYER_CONFIRMED: "Error",
    config.LAYER_DOUBTFUL: "Doubtful",
    config.LAYER_QUOTATION: "Quotation",
    config.LAYER_OPTIONAL: "Style",
    "实质性改动": "Substantive change",
    # 问题类型：prompt/proofread_rules.md 的十个检查维度 + core/comparer.py 的三种差异。
    # LLM 偶尔自拟不在这里的类型名（如"格式规范"），查不到就原样显示中文。
    "错别字与拼写": "Typos & spelling",
    "语法结构问题": "Grammar",
    "标点符号问题": "Punctuation",
    "排版、空白与数字用法": "Layout, spacing & numerals",
    "段内信息一致性": "Internal consistency",
    "上下文语义纠错": "Contextual meaning",
    "引用与成语准确性": "Quotations & idioms",
    "常识与事实性错误": "Factual errors",
    "政治敏感性表述": "Politically sensitive wording",
    "民族与地名规范": "Ethnic & place names",
    "新增内容": "Added text",
    "删除内容": "Deleted text",
    "文字替换": "Replaced text",
    config.PRIORITY_HIGH: "High",
    config.PRIORITY_MEDIUM: "Medium",
    config.PRIORITY_LOW: "Low",
    config.PRIORITY_OPTIONAL: "Optional",
    "待处理": "Pending",
    "已采纳": "Accepted",
    "已拒绝": "Rejected",
    config.TASK_STATUS_ACTIVE: "Active",
    config.TASK_STATUS_RESOLVED: "Resolved",
    config.TASK_STATUS_CLOSED: "Closed",
    config.PROOFREAD_MODE_DEEP: "Deep",
    config.PROOFREAD_MODE_SIMPLIFIED: "Lite",
    # 功能入口名与 records.task_type 共用这两个值
    config.RECORD_TYPE_STANDARD: "Proofreading",
    config.RECORD_TYPE_COMPARE: "Manuscript comparison",
    "历史记录": "History",
    "反馈学习": "Feedback learning",
    # ---- app.py / 侧边栏
    "出版校对AI助手": "AI Proofreading Assistant",
    "校": "P",
    "校对助手": "Proofreading Assistant",
    "**当前任务**　{name}": "**Current task**　{name}",
    "状态：{status}": "Status: {status}",
    "切换任务": "Switch task",
    "功能入口": "Navigation",
    # ---- ui/tasks.py
    "＋新增署名…": "+ Add a name…",
    "当前署名": "Your name",
    "新署名": "New name",
    "填写后即生效": "Takes effect once entered",
    "未填写署名，本次校对记录不会标注完成人。": "No name set. Records from this session won't show who did them.",
    "{n} 条记录 · 创建于 {date}": "{n} records · created {date}",
    "状态": "Status",
    "进入": "Enter",
    "选择任务": "Choose a task",
    "每一次校对都归属于一个任务（比如某本期刊）。先选择要进入的任务，再选择功能。": (
        "Every proofreading run belongs to a task (for example, a journal). "
        "Choose a task first, then pick a function."
    ),
    "显示已解决的任务": "Show resolved tasks",
    "还没有任务，请在下方新建一个。": "No tasks yet. Create one below.",
    "新建任务": "New task",
    "任务名称": "Task name",
    "备注（选填）": "Notes (optional)",
    "已有同名任务「{name}」，请检查是否失误。确认新建请再点击一次「创建并进入」。": (
        "A task named “{name}” already exists. Check that this isn't a mistake. "
        "To create it anyway, click “Create and enter” again."
    ),
    "创建并进入": "Create and enter",
    "任务名称不能为空。": "Task name can't be empty.",
    # ---- ui/cards.py
    "{mode}模式": "{mode} mode",
    "本次结果为0条问题，但同时有{n}条处理失败/异常提示——这很可能不是「文档没有问题」，"
    "而是部分或全部内容没有被真正校对到，请务必查看下方「提示信息」再下结论。": (
        "This run found 0 issues, but also produced {n} failure or warning messages. "
        "That probably doesn't mean the document is clean: some or all of it may not have been "
        "proofread. Check “Messages” below before drawing conclusions."
    ),
    "本次共发现 **{total}** 处：{confirmed_label} {confirmed}、{doubtful_label} {doubtful}、"
    "{quotation_label} {quotation}、{optional_label} {optional}（其中高优先级 {high}）。": (
        "Found **{total}** issues: {confirmed_label} {confirmed}, {doubtful_label} {doubtful}, "
        "{quotation_label} {quotation}, {optional_label} {optional} ({high} high priority)."
    ),
    "总问题数": "Total",
    "高优先级": "High priority",
    "提示信息（{n}条）": "Messages ({n})",
    "未定位": "Unlocated",
    "原文": "Original",
    "建议": "Suggestion",
    "归层依据": "Why this layer",
    "采纳": "Accept",
    "拒绝": "Reject",
    "撤销": "Undo",
    "批注": "Note",
    "批注（可选）": "Note (optional)",
    "追问": "Ask a follow-up",
    "输入追问": "Your question",
    "发送": "Send",
    "正在思考…": "Thinking…",
    "追问失败：{error}": "Follow-up failed: {error}",
    "（该字段仅在标准校对当次运行时于内存中可用，未持久化，此处无法展示）": (
        "(Only available during the proofreading run itself. It isn't saved, so it can't be shown here.)"
    ),
    # ---- ui/page_standard.py
    "已完成 {current}/{total} 块（所有块并发校对中）…": (
        "Done {current}/{total} chunks (all chunks are proofread in parallel)…"
    ),
    "正在校对，请稍候…": "Proofreading, please wait…",
    "文档解析失败：{error}": "Couldn't parse the document: {error}",
    "LLM调用失败（请检查 DASHSCOPE_API_KEY 等配置）：{error}": (
        "LLM call failed (check DASHSCOPE_API_KEY and related settings): {error}"
    ),
    "LLM输出解析失败：{error}": "Couldn't parse the LLM output: {error}",
    "校对过程中发生未预期错误：{error}": "Unexpected error during proofreading: {error}",
    "校对已完成，但保存到数据库失败：{error}。结果未丢失，可以重试保存。": (
        "Proofreading finished, but saving to the database failed: {error}. "
        "The results aren't lost, and you can retry saving."
    ),
    "校对模式": "Proofreading mode",
    "上传文件（PDF / Word）": "Upload a file (PDF / Word)",
    "「{name}」已完成校对，但保存到数据库失败，结果仍保留在内存中，未丢失。": (
        "“{name}” has been proofread, but saving to the database failed. "
        "The results are still in memory and haven't been lost."
    ),
    "重试保存": "Retry saving",
    "开始校对": "Start proofreading",
    "重新校对本文件": "Proofread this file again",
    "页面切换后文件已从浏览器丢失，请重新上传该文件后点击「开始校对」。": (
        "The browser dropped the file when you switched pages. "
        "Upload it again, then click “Start proofreading”."
    ),
    "{layer}（{n}条）": "{layer} ({n})",
    "无": "None",
    "导出Excel": "Export to Excel",
    "导出失败：{error}": "Export failed: {error}",
    "已导出：{path}": "Exported: {path}",
    "下载Excel文件": "Download Excel file",
    # ---- core/exporter.py 的表头/工作表名/文件名（由 ui 传入 label_func() 换算，"原文""批注""未定位"
    # 与问题卡共用上面已有的条目）
    "页码/位置": "Page / location",
    "问题类型": "Issue type",
    "优先级": "Priority",
    "分层标注": "Layer",
    "修改建议": "Suggestion",
    "处理状态": "Status",
    "校对清单": "Proofreading checklist",
    "未命名文档": "Untitled",
    # ---- ui/page_compare.py
    "上传原稿（Word）": "Upload the original manuscript (Word)",
    "上传排版稿（PDF / Word）": "Upload the typeset proof (PDF / Word)",
    "请分别上传原稿和排版稿。": "Upload both the original manuscript and the typeset proof.",
    "开始比对": "Start comparison",
    "正在比对，请稍候…": "Comparing, please wait…",
    "比对过程中发生未预期错误：{error}": "Unexpected error during comparison: {error}",
    "比对已完成，但保存到数据库失败：{error}，请重试。": (
        "Comparison finished, but saving to the database failed: {error}. Please try again."
    ),
    "共发现 {n} 处实质性内容改动（排版调整不计入，已自动过滤）。": (
        "Found {n} substantive content changes (layout-only changes are filtered out)."
    ),
    "未发现排版稿与原稿之间的实质性内容改动。": (
        "No substantive content changes between the typeset proof and the original."
    ),
    # ---- ui/page_history.py
    "改归属任务": "Move to another task",
    "{name}（{status}）": "{name} ({status})",
    "移动到": "Move to",
    "确认移动": "Confirm move",
    "只显示当前任务「{name}」下的校对记录。": "Showing only records in the current task, “{name}”.",
    "当前任务下还没有校对记录。": "No records in this task yet.",
    "时间": "Time",
    "文档名": "Document",
    "完成人": "By",
    "类型": "Type",
    "模式": "Mode",
    "总数": "Total",
    "选择一条记录查看详情": "Choose a record to view",
    "完成人：{author}": "By: {author}",
    # ---- ui/page_feedback.py / ui/actions.py
    "当前生效的反馈规则": "Active feedback rules",
    "以下规则由历史拒绝记录经LLM语义总结得出，已注入校对提示词，AI校对时会主动规避这些模式。": (
        "These rules are summarized by the LLM from past rejections and added to the "
        "proofreading prompt, so the AI avoids these patterns."
    ),
    "暂无总结出的规则。": "No rules yet.",
    "重新生成规则": "Regenerate rules",
    "规则重新生成失败，详见日志。": "Couldn't regenerate the rules. See the log for details.",
    "原始反馈记录": "Rejection history",
    "暂无反馈学习记录。": "No rejections recorded yet.",
    "[{issue_type}] 原文：{text}": "[{issue_type}] Original: {text}",
    "建议：{text}": "Suggestion: {text}",
    "AI说明：{reason} · 记录时间：{time}": "AI's reasoning: {reason} · Recorded: {time}",
    "（无）": "(none)",
    "撤销此条反馈": "Undo this rejection",
    "正在把规则和拒绝记录翻译成英文…": "Translating the rules and rejection history into English…",
    "暂时无法翻译，以下显示中文原文。刷新页面可重试。": (
        "Couldn't translate right now, so the original Chinese is shown below. Reload the page to try again."
    ),
    "正在根据本轮反馈更新规避规则…": "Updating avoidance rules from this round's feedback…",
}

# 位置字符串由 core/parser 与 core/comparer 生成（"第3页左栏""第3页第2栏""(原稿)第5段"），
# 按出现顺序逐条替换；先换"第N页"再换"第N栏"，"第3页第2栏"才不会被误拆。
_LOCATION_EN = (
    (re.compile(r"^\(原稿\)"), "(original) "),
    (re.compile(r"第(\d+)页"), r"p. \1"),
    (re.compile(r"左栏"), ", left column"),
    (re.compile(r"右栏"), ", right column"),
    (re.compile(r"通栏"), ", full width"),
    (re.compile(r"第(\d+)栏"), r", column \1"),
    (re.compile(r"第(\d+)段"), r"para. \1"),
)


def current_lang() -> str:
    return st.session_state.get(LANG_KEY, config.UI_DEFAULT_LANG)


def _translate(text, lang: str):
    if lang == "zh" or not isinstance(text, str):
        return text
    return _EN.get(text, text)


def t(text: str, /, **kwargs) -> str:
    """界面文案。text 是中文原文，同时充当查表的 key；有 kwargs 时按 str.format 填占位符。

    text 是仅限位置参数，占位符因此可以取任何名字（包括 text 本身，如 "建议：{text}"）。
    """
    text = _translate(text, current_lang())
    return text.format(**kwargs) if kwargs else text


def label(value):
    """数据值（层级/优先级/状态/模式/记录类型）的显示名；None 原样返回（如原稿比对记录没有 mode）。"""
    return _translate(value, current_lang())


def label_func():
    """给 format_func 用的 label，在渲染当下就把语言定死。

    AppTest 会在测试线程里重新调用渲染时登记的 format_func 来换算选中项，那里读不到会话
    语言；直接传 label 的话，会话语言与 config 默认值不同时就对不上选项。定死之后浏览器里
    行为不变，切换语言再交互的场景也能在 AppTest 里测到。
    """
    lang = current_lang()
    return lambda value: _translate(value, lang)


def lang_key(key: str, lang: str | None = None) -> str:
    """选项显示文字随语言变化的单选/下拉用的 widget key，理由见模块 docstring。
    lang 只给测试用（测试线程里读不到会话语言）。"""
    return f"{key}__{lang or current_lang()}"


def remembered_choice(widget, title: str, options, *, key: str, **kwargs):
    """跨语言保持选择的单选/下拉：widget 是 st.radio / st.sidebar.radio 之类。

    session_state[key] 存语言无关的选项常量，换成另一种语言的新控件时用它定默认选中项。
    """
    stored = st.session_state.get(key)
    value = widget(
        title,
        options,
        index=options.index(stored) if stored in options else 0,
        key=lang_key(key),
        format_func=label_func(),
        **kwargs,
    )
    st.session_state[key] = value
    return value


def location(text: str | None) -> str | None:
    if not text or current_lang() == "zh":
        return text
    for pattern, repl in _LOCATION_EN:
        text = pattern.sub(repl, text)
    return text


def render_language_switch() -> None:
    """侧边栏的语言开关。必须在任务闸门（app.py 的 st.stop()）之前渲染：带 key 的控件
    某次运行没被渲染，Streamlit 会在那次运行结束时清掉它的状态，选好的语言就丢了。"""
    if LANG_KEY not in st.session_state:
        st.session_state[LANG_KEY] = config.UI_DEFAULT_LANG
    st.sidebar.radio(
        "Language / 语言",
        LANGS,
        key=LANG_KEY,
        format_func=_LANG_NAMES.get,
        horizontal=True,
    )
