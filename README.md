# AI Proofreading Assistant

English | [简体中文](README.zh-CN.md)

An AI proofreading tool that helps users quickly find errors in documents and compile them into Excel.

The tool is built for **Chinese-language documents**, so the proofreading rules, the prompts and the AI's findings are in Chinese. The interface is in English by default and can be switched to Chinese from the sidebar.

## Features

- **Document parsing**: PDF (auto-detects single-, two- and four-column layouts; auto-detects whether a page has a native text layer or needs OCR) and Word
- **Parsing artifact cleanup**: broken glyph mappings in PDFs exported from typesetting software are repaired in bulk during parsing
- **Long-document chunking**: documents are split into overlapping chunks, and each chunk is proofread by the LLM
- **Two proofreading modes**:
  - *Deep*: publication-grade proofreading with ten rule categories in total. These are mechanical errors (typos, grammar, punctuation, spacing and number formatting, consistency within a paragraph), meaning and content (contextual meaning, accuracy of quotations and idioms, factual errors), and sensitive issues (political wording, official names of ethnic groups and places)
  - *Lite*: keeps only the typo, grammar and sensitivity checks
- **Layered results**: each issue is classified as Error / Doubtful / Quotation / Style
- **Feedback learning**: when editors reject the same kind of issue several times, an LLM summarizes that rejection history into rules and injects them into later proofreading prompts, so the tool stops repeating unhelpful findings
- **Follow-up questions**: ask the AI about the reasoning behind any specific issue
- **Manuscript comparison**: sentence-level diff between the original Word manuscript and the typeset PDF/Word proof, to catch substantive content changes
- **Task management**: each proofreading run can belong to a task, and a task accumulates multiple rounds of records
- **Streamlit interface**: standard proofreading, manuscript comparison, history, and feedback-learning management
- **Attribution**: each record notes who did it, for traceability when several people collaborate 
- **Excel export**

## Installation & Quick Start

Requires Python 3.11.

```bash
git clone https://github.com/highingbro/AI_Proofreading_Assistant.git
cd AI_Proofreading_Assistant

# Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1     # Windows PowerShell
source .venv/bin/activate      # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Set your API key (required). LLM_BASE_URL / LLM_MODEL are optional and fall back to defaults
$env:DASHSCOPE_API_KEY = "sk-your-key"                  # Windows PowerShell
export DASHSCOPE_API_KEY="sk-your-key"                  # macOS/Linux

streamlit run app.py
```

On first launch, the database and directories under `data/` are created automatically. The browser opens on the **task selection screen**. Create a task (e.g. "Journal A") and enter it, and the feature menu appears in the left sidebar.

### Other Requirements

- `PADDLE_DEVICE = "auto"` in `config.py` detects an available GPU at runtime, so you don't need to change it by hand.
- The first OCR run downloads model weights to `~/.paddlex/official_models`, which requires internet access. Later runs use the local cache.

## Data Storage

- `data/app.db`: all tasks, proofreading records, issue details, and feedback-learning data
- `data/uploads/`: temporary storage for uploaded files, used only for parsing; old files are cleaned up automatically
- `data/exports/`: exported Excel files
- `data/app.log`: runtime log

## Running Tests

```bash
pytest tests/                    # Run all tests (integration smoke tests that use real API quota are skipped by default)
pytest tests/test_classifier.py  # Run tests for a specific module
pytest -m integration            # Manually run the integration smoke tests (uses real API quota)
```

### Sample Test Documents

| File | Content |
|---|---|
| `sample.pdf` | Any **single-column** PDF **with a text layer** |
| `sample.docx` | Any Word document with non-empty body text |
| `sample_single_column.pdf` | A **scanned document with no text layer** (images only, e.g. a scanned or photographed paper document), **single-column**, at least 1 page |
| `sample_double_column.pdf` | A **scanned document with no text layer**, **two-column**, at least 1 page, with no more than 4,500 characters in any single layout region |
