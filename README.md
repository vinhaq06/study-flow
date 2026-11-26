# ✨ StudyFlow — AI-Powered Spaced Repetition & Exam Prep Platform

**StudyFlow** is a full-stack, multi-user web application that transforms static lecture slides (PDFs) into active-recall flashcards powered by the **SM-2 Spaced Repetition algorithm** and a **PDF-grounded AI Tutor**.

🔗 **Live Demo:** `https://study-tool-fage.onrender.com/` 
*(Tip: Register a new account in seconds or use a demo account to explore the workspace.)*

---

## 🎯 Overview

Students often spend hours passively re-reading lecture slides and manually formatting flashcards—especially when dealing with mathematical formulas and diagrams. **StudyFlow** automates the entire study pipeline:

1. **Ingest:** Upload lecture PDFs; the system classifies each page (text, formula, diagram, or scan) and extracts structured Q&A flashcards using multimodal Gemini models.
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

* **Zero-Config Dual-Database Adapter (`core/db.py`):** Engineered a unified SQL execution layer that seamlessly switches between **SQLite** (for zero-setup local development) and **PostgreSQL on Neon** (for persistent cloud production) based on environment variables.
* **Single-Service Production Deployment:** FastAPI serves both the RESTful API (`/api/*`) and the compiled React Single-Page Application (`frontend/dist`), eliminating CORS overhead and simplifying deployment on **Render**.
* **Asynchronous Background Extraction:** Long-running PDF AI generation jobs run non-blockingly with live status indicators, allowing users to continue studying while cards are generated.

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic, `itsdangerous` |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, KaTeX |
| **AI & Document Processing** | Google Gemini API (`google-genai`), PyMuPDF (`pymupdf`) |
| **Database** | PostgreSQL (Neon Serverless), SQLite |
| **Deployment** | Render (Web Service), GitHub CI/CD |

---

## 💻 Local Development Setup

### 1. Clone the repository
```bash
git clone https://github.com/vinhaq06/study-tool.git
cd study-tool

### 2. Backend Setup (FastAPI)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt