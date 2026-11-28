# ✨ StudyFlow — AI-Powered Spaced Repetition & Exam Prep Platform

**StudyFlow** is a full-stack, multi-user web application that transforms static lecture slides (PDFs) into active-recall flashcards powered by the **SM-2 Spaced Repetition algorithm** and a **PDF-grounded AI Tutor**.

🔗 **Live Demo:** https://study-tool-fage.onrender.com/
*(Tip: Hosted on Render's free tier—the first load may take ~30s to wake up. Register an account in seconds to explore the workspace.)*

---

## 🎯 Overview

Students often spend hours passively re-reading lecture slides and manually formatting flashcards—especially when dealing with mathematical formulas and diagrams. **StudyFlow** automates the entire study pipeline:

1. **Ingest:** Upload lecture PDFs; a zero-token local classifier categorizes each page (`text`, `formula`, `diagram`, or `scan`) and routes them through a cost-optimized hybrid Gemini pipeline to extract structured Q&A flashcards.
2. **Clarify:** Ask questions in an integrated AI Tutor grounded directly in the uploaded PDF, and convert useful explanations into flashcards with one click.
3. **Retain:** Schedule reviews automatically using the SM-2 algorithm, prioritized around upcoming exam dates.

---

## 🚀 Key Features

* **Multimodal PDF-to-Flashcard Studio:** Automatically analyzes PDF pages, separates plain text from visual diagrams/formulas, extracts Q&A pairs in the background, and attaches rendered page snapshots to visual cards.
* **PDF-Grounded AI Tutor:** Context-aware chat assistant inside every deck workspace with direct PDF attachment, LaTeX math rendering, and one-click *"Save as Flashcard"* functionality.
* **SM-2 Spaced Repetition Engine:** Calculates optimal review intervals (`Again`, `Hard`, `Good`, `Easy`) with real-time interval previews and full keyboard shortcut support (`Space`, `1–4`).
* **Exam Countdown & Calendar:** Interactive monthly exam schedule with urgency indicators and direct linking between exams and study decks.
* **Multi-User Isolation & AI Quota Guardrails:** Secure user authentication (PBKDF2-SHA256 hashing + signed time-limited tokens), strict per-user data isolation, and daily per-user AI rate limiting.
* **Analytics & Portability:** Tracks daily review streaks, 14-day review activity charts, and supports full CSV / SQLite backup & restore.

---

## 🏗️ Architecture & Technical Highlights

* **Token & Latency Optimization (Hybrid PDF Pipeline):** Instead of sending raw PDFs or rasterizing every slide into high-res images, `ai/page_classifier.py` uses **PyMuPDF** heuristics (character density, vector drawing operators, math fonts) to classify pages locally at **zero token cost**:
  * **Zero-Token Junk Filtering:** Automatically skips title slides, tables of contents, and reference pages before any LLM call.
  * **Markdown Text Chunking:** Extracts clean Markdown from text-heavy slides (stripping repeated headers/footers) and groups adjacent pages into token-efficient batches.
  * **Selective Multimodal Vision Batching:** Only renders pages containing diagrams, complex formulas, or scans into PNGs, batching multiple visual pages (up to 3 per request) to cut API round-trips, latency, and token overhead while preserving snapshots for visual cards.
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

### Reproduce the Benchmark

```bash
# 1. Fast local structure & token estimation (0 API quota used)
python scripts/benchmark.py "path/to/your/slides.pdf"

# 2. Live Gemini API benchmark (measures real usage_metadata tokens & wall-clock latency)
python scripts/benchmark.py "path/to/your/slides.pdf" --live
```

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.13, FastAPI, Uvicorn, Pydantic, `itsdangerous` |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, KaTeX |
| **AI & Document Processing** | Google Gemini API (`google-genai`), PyMuPDF (`pymupdf`) |
| **Database** | PostgreSQL (Neon Serverless), SQLite |
| **Deployment** | Render (Web Service), GitHub CI/CD |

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

Create a `.env` file in the root directory:

```env
GEMINI_API_KEYS=your_gemini_api_key_here
SECRET_KEY=your_local_secret_key
DAILY_AI_LIMIT=50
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