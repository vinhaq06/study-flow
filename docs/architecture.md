# StudyFlow — System Architecture & Data Flow

## 1. High-Level System Architecture

StudyFlow follows a **single-service modular architecture** where FastAPI serves both the RESTful backend (`/api/*`) and the compiled React SPA (`frontend/dist`), backed by a dual-engine SQL adapter (SQLite / PostgreSQL) and a hybrid Google Gemini pipeline.

```mermaid
flowchart TB
    subgraph CLIENT["01 · Client Layer (React 18 + TypeScript + Vite)"]
        direction LR
        DECK["Deck & Flashcard<br/>Workspace"]
        PDF_UI["PDF Studio &<br/>Page Triage UI"]
        TUTOR_UI["AI Tutor Chat<br/>(KaTeX + Citations)"]
        REVIEW["SM-2 Review &<br/>Exam Calendar"]
    end

    subgraph BACKEND["02 · Application Layer (FastAPI — server.py + api/)"]
        direction TB
        DEPS["api/dependencies.py (Shared Guardrails & State)<br/>Bearer / Dual-Auth · IP Rate Limit (15/min) · Per-User Isolation · Atomic Quota"]
        subgraph ROUTES["Domain Routers (api/*.py)"]
            direction LR
            AUTH_API["auth.py · dashboard.py<br/>stats.py · backup.py"]
            PDF_API["pdf.py (/api/pdf/*)<br/>Streamed Upload & Batch Gen"]
            TUTOR_API["tutor.py (/api/tutor/*)<br/>Context-Grounded QA"]
            SRS_API["exams.py · decks.py · cards.py<br/>SM-2 & Study Management"]
        end
        DEPS --> AUTH_API & PDF_API & TUTOR_API & SRS_API
    end

    subgraph AI["03 · AI & Retrieval Engine (ai/)"]
        direction LR
        CLS["Zero-Token Classifier<br/>PyMuPDF Heuristics"]
        RAG["Hybrid RAG Engine<br/>BM25 + Dense Cosine (RRF)"]
        LLM["Gemini Client Wrapper<br/>Key Rotation · RPM Pacing · Fallback"]
    end

    subgraph DATA["04 · Persistence & Storage Layer"]
        direction LR
        DB[("SQLite / PostgreSQL<br/>Users · Exams · Decks<br/>Cards · Reviews · Quotas")]
        IMG_DIR[("Static Image Storage<br/>/data/images/*.png")]
        PDF_MEM[("In-Memory PDF Store<br/>PDF_STORE (Per-User · 1h TTL · Cap 5)")]
    end

    GEMINI(["Google Gemini API<br/>Text & Vision Models"])

    CLIENT -->|"REST JSON / Chunked PDF"| DEPS

    PDF_API --> CLS
    PDF_API --> LLM
    PDF_API --> IMG_DIR
    PDF_API --> PDF_MEM

    TUTOR_API --> RAG
    TUTOR_API --> LLM
    RAG --> PDF_MEM

    DEPS --> DB
    AUTH_API & SRS_API --> DB

    LLM -->|"Prompt / Multimodal Batch"| GEMINI
    GEMINI -->|"Structured JSON / Answer"| LLM

    classDef client fill:#EBF3FF,stroke:#3B82F6,color:#1E3A8A,stroke-width:1.5px
    classDef backend fill:#ECFDF5,stroke:#10B981,color:#065F46,stroke-width:1.5px
    classDef ai fill:#F5F3FF,stroke:#8B5CF6,color:#4C1D95,stroke-width:1.5px
    classDef data fill:#FFFBEB,stroke:#F59E0B,color:#78350F,stroke-width:1.5px
    classDef ext fill:#FEF2F2,stroke:#EF4444,color:#7F1D1D,stroke-width:1.5px

    class DECK,PDF_UI,TUTOR_UI,REVIEW client
    class DEPS,AUTH_API,PDF_API,TUTOR_API,SRS_API backend
    class CLS,RAG,LLM ai
    class DB,IMG_DIR,PDF_MEM data
    class GEMINI ext
```

---

## 2. End-to-End Data Flow

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as React Frontend
    participant API as FastAPI Routers & Deps
    participant CLS as Page Classifier
    participant RAG as Hybrid RAG
    participant LLM as Gemini API
    participant STORE as PDF_STORE & Images
    participant DB as SQLite / PostgreSQL

    Note over User,DB: Flow 1 — Local PDF Triage (0 LLM Tokens)
    User->>UI: Upload lecture.pdf
    UI->>API: POST /api/pdf/analyze (64 KB chunks, max 20 MB)
    API->>CLS: Inspect text density, math fonts & vector ops
    CLS-->>API: Page classifications (text, formula, diagram, scan, skip)
    API->>STORE: Cache PDF bytes & metadata (PDF_STORE_LOCK, 1h TTL)
    API-->>UI: Return pdf_id & page plan
    UI-->>User: Render page selection table & authenticated previews

    Note over User,DB: Flow 2 — Hybrid Flashcard Generation
    User->>UI: Confirm selected pages & generate
    UI->>API: POST /api/pdf/generate
    API->>DB: Atomic quota check (BEGIN IMMEDIATE / PG Conditional Upsert)
    alt Daily quota exceeded
        DB-->>API: Limit reached
        API-->>UI: 429 Too Many Requests
    else Quota available
        DB-->>API: Quota incremented
        API->>STORE: Verify ownership & read cached PDF pages
        API->>LLM: Send Markdown text batches + PNG batches (max 3/req)
        LLM-->>API: Structured Q&A JSON with (tr. N) citations
        API->>STORE: Save diagram snapshots to /data/images/
        API-->>UI: Return generated cards & image URLs
        User->>UI: Save cards to deck
        UI->>API: POST /api/cards/bulk
        API->>DB: Insert deduplicated cards (SM-2 interval = 0)
        DB-->>API: Saved count
    end

    Note over User,DB: Flow 3 — Hybrid-RAG AI Tutor
    User->>UI: Ask question about uploaded PDF
    UI->>API: POST /api/tutor/chat
    API->>STORE: Verify PDF ownership (if pdf_id attached)
    API->>DB: Atomic quota check (DAILY_AI_LIMIT)
    API->>RAG: Chunk (750 chars, 120 overlap) & fuse BM25 + Dense ranks (RRF)
    RAG-->>API: Top-K grounded passages
    API->>LLM: Generate cited answer from context
    LLM-->>API: Grounded response with [Trang N] citations
    API-->>UI: Return reply & retrieved page numbers

    Note over User,DB: Flow 4 — SM-2 Spaced Repetition Review
    User->>UI: Rate flashcard (1=Again, 3=Hard, 4=Good, 5=Easy)
    UI->>API: POST /api/cards/{id}/review
    API->>DB: Load card SM-2 state (ease, interval, repetitions)
    API->>API: Compute updated SM-2 schedule
    API->>DB: Persist review log & next_review date
    DB-->>API: Commit OK
    API-->>UI: Return next_review & new interval
```

---

## 3. Database Entity-Relationship Diagram (ERD)

StudyFlow enforces multi-tenant data isolation at the application query layer and relational schema level across both **SQLite** (local/single-node) and **PostgreSQL** (production) via `core/db.py`, with intentional DDL differences documented below:

```mermaid
erDiagram
    USERS ||--o{ EXAMS : "owns (FK)"
    USERS ||--o{ DECKS : "owns (FK)"
    USERS ||--o{ USER_AI_USAGE : "tracks quota (FK)"
    EXAMS ||--o{ DECKS : "groups (ON DELETE SET NULL)"
    DECKS ||--o{ CARDS : "contains (ON DELETE CASCADE)"

    USERS {
        int id PK
        string username UK
        string password_hash
        string created_at
    }
    EXAMS {
        int id PK
        int user_id FK
        string name
        string exam_datetime
    }
    DECKS {
        int id PK
        int user_id FK
        string name
        int exam_id FK
    }
    CARDS {
        int id PK
        int deck_id FK
        text front
        text back
        string image_path
        string next_review
        int interval
        float ease
        int repetitions
    }
    REVIEW_LOGS {
        int id PK
        int user_id
        int card_id
        int deck_id
        int rating
        string reviewed_on
    }
    API_USAGE {
        string day PK
        string model PK
        int count
    }
    USER_AI_USAGE {
        int user_id PK,FK
        string day PK
        int count
    }
```

**Intentional Engine Differences & Schema Design Notes (SQLite vs. PostgreSQL):**
* **Tenant `user_id` Nullability (`EXAMS` & `DECKS`):** SQLite defines `user_id INTEGER REFERENCES users(id) ON DELETE CASCADE` (nullable) so pre-existing local records can be claimed automatically by the first registered user; PostgreSQL enforces `user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE`.
* **Decoupled `REVIEW_LOGS` (No Database-Level FKs):** `user_id`, `card_id`, and `deck_id` intentionally omit `FOREIGN KEY` constraints so study streak and daily heatmap analytics remain intact even after cards or decks are deleted.
* **Global Telemetry vs. Per-User Quota (`API_USAGE` vs. `USER_AI_USAGE`):** `API_USAGE` records aggregate system-wide Gemini calls per `(day, model)` for cost/rate monitoring, whereas `USER_AI_USAGE` enforces per-tenant daily AI caps per `(user_id, day)` using `BEGIN IMMEDIATE` on SQLite and conditional row-level `INSERT ... ON CONFLICT DO UPDATE` on PostgreSQL.

---

## 4. Core Component Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `server.py` | Application initialization, lifespan hooks, CORS middleware, router registration, and static SPA/image serving. |
| `api/dependencies.py` | Bearer & dual-auth (`?token=`) verification, per-user & PDF ownership checks, IP rate limiting, daily AI quota enforcement, and thread-safe `PDF_STORE` state. |
| `api/auth.py` | User registration, login, and current session profile (`/api/auth/*`). |
| `api/pdf.py` | Chunked PDF upload streaming, page triage orchestration, multimodal flashcard generation, and authenticated page rendering (`/api/pdf/*`). |
| `api/tutor.py` | Context-grounded Hybrid-RAG AI Tutor chat endpoint (`/api/tutor/*`). |
| `api/cards.py`, `decks.py`, `exams.py` | Tenant-scoped CRUD operations and SM-2 spaced repetition review scheduling. |
| `api/dashboard.py`, `stats.py`, `backup.py` | Exam countdown aggregation, study streak/usage analytics, and user-isolated CSV/SQLite backups. |
| `ai/page_classifier.py` | Local heuristic triage using PyMuPDF (character count, vector drawing ops, math Unicode/font detection) to skip junk slides and route pages. |
| `ai/llm.py` | Gemini API wrapper supporting multi-key round-robin rotation, RPM rate pacing, automatic fallback model switching, and recursive JSON card parsing. |
| `ai/rag.py` | Page-aware text chunking (`750` chars, `120` overlap), BM25 + Dense embedding scoring (with TF-IDF n-gram fallback), and Reciprocal Rank Fusion (RRF). |
| `core/db.py` | Dual-backend database adapter (SQLite & PostgreSQL), schema migrations, parameterized CRUD, and atomic quota transactions. |
| `core/sm2.py` | Pure implementation of the SuperMemo-2 (SM-2) spaced repetition algorithm. |

---

## 5. Key Architectural Trade-offs

- **Heuristic Triage over VLM-for-All:** Running a local PyMuPDF classifier (`~255ms`) before calling Gemini sacrifices ~1% edge-case recall on hybrid layouts in exchange for cutting input tokens by **~59.8%** and API calls by **~69.2%**.
- **Single-Service Modular Routers over Microservices:** Separating endpoints into domain `APIRouter` modules backed by a single `api/dependencies.py` state owner eliminates circular imports and preserves clean domain boundaries while keeping zero-latency in-memory PDF caching and single-container deployment.
- **SQLite/PostgreSQL Dual Adapter without Heavy ORM:** Keeping raw parameterized SQL in `core/db.py` eliminates ORM overhead and enables zero-config local execution (`data/study.db`) while remaining compatible with Neon PostgreSQL in production.