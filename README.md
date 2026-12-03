# ✨ StudyFlow — AI-Powered Spaced Repetition & Exam Prep Platform

**StudyFlow** is a full-stack, multi-user web application that transforms static lecture slides (PDFs) into active-recall flashcards powered by the **SM-2 Spaced Repetition algorithm** and a **Hybrid-RAG AI Tutor**.

🔗 **Live Demo:** https://study-tool-fage.onrender.com/  
*(Tip: Hosted on Render's free tier—the first load may take ~30s to wake up. Register an account in seconds to explore the workspace.)*

---

## 🎯 Overview

Students often spend hours passively re-reading lecture slides and manually formatting flashcards—especially when dealing with mathematical formulas and diagrams. **StudyFlow** automates the entire study pipeline:

1. **Ingest:** Upload lecture PDFs; a zero-token local classifier categorizes each page (`text`, `formula`, `diagram`, or `scan`) and routes them through a cost-optimized hybrid Gemini pipeline to extract structured Q&A flashcards.
2. **Clarify:** Ask questions in an integrated AI Tutor powered by **Hybrid BM25 + Dense Retrieval (RRF)** grounded directly in the uploaded PDF, and convert useful explanations into flashcards with one click.
3. **Retain:** Schedule reviews automatically using the SM-2 algorithm, prioritized around upcoming exam dates.

---

## 🚀 Key Features

* **Multimodal PDF-to-Flashcard Studio:** Automatically analyzes PDF pages, separates plain text from visual diagrams/formulas, extracts Q&A pairs in the background, and attaches rendered page snapshots to visual cards.
* **Hybrid-RAG AI Tutor:** Context-aware chat assistant inside every deck workspace with direct PDF attachment, page-cited answers (`[Trang N]`), LaTeX math rendering, and one-click *"Save as Flashcard"* functionality.
* **SM-2 Spaced Repetition Engine:** Calculates optimal review intervals (`Again`, `Hard`, `Good`, `Easy`) with real-time interval previews and full keyboard shortcut support (`Space`, `1–4`).
* **Exam Countdown & Calendar:** Interactive monthly exam schedule with urgency indicators and direct linking between exams and study decks.
* **Multi-User Isolation & AI Quota Guardrails:** Secure user authentication (PBKDF2-SHA256 hashing + signed time-limited tokens), strict per-user data isolation, and atomic daily per-user AI rate limiting.
* **Analytics & Portability:** Tracks daily review streaks, 14-day review activity charts, and supports full CSV / SQLite backup & restore.

---

## 🏗️ Architecture & Technical Highlights

> 📐 **Detailed Diagrams:** See [`docs/architecture.md`](docs/architecture.md) for the full Mermaid **System Architecture Diagram**, **End-to-End Data Flow (`PDF → Flashcard → RAG → Review`)**, and architectural trade-offs.

* **Token & Latency Optimization (Hybrid PDF Pipeline):** Instead of sending raw PDFs or rasterizing every slide into high-res images, `ai/page_classifier.py` uses **PyMuPDF** heuristics (character density, vector drawing operators, math fonts) to classify pages locally at **zero token cost**:
  * **Zero-Token Junk Filtering:** Automatically skips title slides, tables of contents, and reference pages before any LLM call.
  * **Markdown Text Chunking:** Extracts clean Markdown from text-heavy slides (stripping repeated headers/footers) and groups adjacent pages into token-efficient batches.
  * **Selective Multimodal Vision Batching:** Only renders pages containing diagrams, complex formulas, or scans into PNGs, batching multiple visual pages (up to 3 per request) to cut API round-trips, latency, and token overhead while preserving snapshots for visual cards.
* **Hybrid RAG Retrieval Engine (`ai/rag.py`):** To support long lecture decks (100+ pages) without context truncation or inflated token costs, the AI Tutor splits slide text into page-aware overlapping chunks (`750` chars, `120`-char overlap) and combines **BM25** lexical scoring with **Dense Cosine Similarity** (`text-embedding-004` / `gemini-embedding-001`, with automatic TF-IDF n-gram fallback) via **Reciprocal Rank Fusion (RRF)**:

  ```math
  \text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{BM25}}(d)} + \frac{1}{60 + \text{rank}_{\text{Dense}}(d)}
  ```
* **Zero-Config Dual-Database Adapter (`core/db.py`):** Engineered a unified SQL execution layer that seamlessly switches between **SQLite** (for zero-setup local development) and **PostgreSQL on Neon** (for persistent cloud production) based on environment variables.
* **Single-Service Production Deployment:** FastAPI serves both the RESTful API (`/api/*`) and the compiled React Single-Page Application (`frontend/dist`), eliminating CORS overhead and simplifying deployment on **Render**.
* **Asynchronous Background Extraction:** Long-running PDF AI generation jobs run non-blockingly with live status indicators, allowing users to continue studying while cards are generated.

---

## 📊 Performance & Token Optimization Benchmark

Evaluated end-to-end on a 13-page university lecture deck (*Introduction to Philosophy*, containing mixed SmartArt text frames, cover/TOC slides, and full-page illustrations) comparing a **Naive Per-Page Vision Baseline** against the **StudyFlow Hybrid Pipeline** using `scripts/benchmark.py --live`:

| Benchmark Metric | Naive Per-Page Vision | StudyFlow Pipeline | Improvement |
| :--- | :---: | :---: | :---: |
| **Local Triage & Noise Filtering** | None (processes 100% of pages) | Filtered 2/13 pages in `255ms` | **-15.4%** redundant pages |
| **LLM API Requests (RPM)** | `13` requests | `4` batched requests | **-69.2%** API calls |
| **Input Tokens Consumed (Live)** | `~23,166` tokens | `9,312` tokens | **-59.8%** input tokens |
| **End-to-End Processing Latency** | `~93.5s` | `33.9s` | **-63.8%** latency |

> *Caveat:* Current metrics represent a preliminary benchmark on a compact 13-page evaluation deck; larger multi-document ablation benchmarks are tracked in the engineering roadmap.

### Reproduce the Benchmark

```bash
# 1. Fast local structure & token estimation (0 API quota used)
python scripts/benchmark.py "path/to/your/slides.pdf"

# 2. Live Gemini API benchmark (measures real usage_metadata tokens & wall-clock latency)
python scripts/benchmark.py "path/to/your/slides.pdf" --live
```

---

## 🧪 LLM Evaluation (LLM-as-a-Judge & RAG Groundedness)

Evaluated via `scripts/eval.py --live` using an independent zero-temperature Gemini judge (`temperature=0.0`) across multi-topic STEM slides (Physics, Machine Learning, Probability Theory) and in-scope / out-of-scope tutor queries:

| Evaluation Metric | Score | Target |
| :--- | :---: | :---: |
| **Flashcard JSON & Schema Compliance** | **100.0% (5/5)** | >= 98% |
| **Flashcard Faithfulness (LLM-as-a-Judge)** | **100.0% (5/5)** | >= 95% |
| **Source Page Citation Accuracy `(tr. N)`** | **100.0% (5/5)** | >= 95% |
| **Self-Contained Question Rate (No Blind Refs)** | **100.0% (5/5)** | 100% |
| **AI Tutor RAG Groundedness & Refusal Acc.** | **100.0% (5/5)** | >= 90% |

### Reproduce the Evaluation

```bash
# 1. Fast offline parser & Markdown table normalization check (0 API quota used)
python scripts/eval.py

# 2. Live LLM-as-a-Judge & Hybrid RAG evaluation
python scripts/eval.py --live
```

---

## 🛡️ Automated Testing & CI Quality Gates

Every push and pull request runs automated linting (`ruff`) and a **42-test Pytest suite** via GitHub Actions covering:

* **Tenant Isolation & Auth (`tests/test_security_isolation.py`):** Verifies bearer token authentication (`401`) and prevents cross-user access or modification of decks, cards, and exams (`403`/`404`).
* **Concurrency & Quota Enforcement (`tests/test_quota_concurrency.py`):** Fires concurrent multi-threaded AI requests (`ThreadPoolExecutor`) to verify atomic per-user daily quota enforcement (`429 Too Many Requests`) without race conditions.
* **Edge Cases & Fault Tolerance (`tests/test_edge_cases.py`):** Validates graceful rejection of non-PDF, 0-byte, and corrupted PDF uploads (`400 Bad Request`), malformed LLM JSON outputs, and upstream API failures.
* **Core Algorithms & Persistence (`test_sm2.py`, `test_chat.py`, `test_db_cards.py`, `test_stats_and_backup.py`):** Unit and integration tests for SM-2 scheduling intervals, context trimming, CSV round-trip backup, and daily usage rollovers.

```bash
# Run linter and full test suite locally
ruff check .
pytest -v
```

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.13, FastAPI, Uvicorn, Pydantic, `itsdangerous` |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, KaTeX |
| **AI & Retrieval** | Google Gemini API (`google-genai`), Hybrid BM25 + Embedding RAG (RRF), PyMuPDF (`pymupdf`) |
| **Database** | PostgreSQL (Neon Serverless), SQLite |
| **Quality & Deployment** | GitHub Actions CI, Ruff, Pytest, Render (Web Service) |

---

## 💻 Local Development Setup

### 1. Clone the repository

```bash
git clone [https://github.com/vinhaq06/study-tool.git](https://github.com/vinhaq06/study-tool.git)
cd study-tool
```

### 2. Backend Setup (FastAPI)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

Start the API server:

```bash
uvicorn server:app --reload --port 8000
```

### 3. Frontend Setup (React + Vite)

In a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. *(Note: If `DATABASE_URL` is omitted locally, StudyFlow automatically initializes a local SQLite database at `data/study.db`.)*