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

    subgraph BACKEND["02 · Application Layer (FastAPI — server.py)"]
        direction TB
        GATE["Auth & Guardrails<br/>Bearer Token · Per-User Isolation · Atomic Quota"]
        subgraph ROUTES["Domain Endpoints"]
            direction LR
            PDF_API["/api/pdf/*<br/>Analyze & Batch Generate"]
            TUTOR_API["/api/tutor/chat<br/>Context-Grounded QA"]
            SRS_API["/api/cards/* & /api/exams/*<br/>SM-2 & Study Management"]
        end
        GATE --> PDF_API & TUTOR_API & SRS_API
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
        PDF_MEM[("In-Memory PDF Store<br/>_PDF_STORE (Per-User · 1h TTL)")]
    end

    GEMINI(["Google Gemini API<br/>Text & Vision Models"])

    CLIENT -->|"REST JSON / Multipart PDF"| GATE

    PDF_API --> CLS
    PDF_API --> LLM
    PDF_API --> IMG_DIR
    PDF_API --> PDF_MEM

    TUTOR_API --> RAG
    TUTOR_API --> LLM
    RAG --> PDF_MEM

    GATE --> DB
    SRS_API --> DB

    LLM -->|"Prompt / Multimodal Batch"| GEMINI
    GEMINI -->|"Structured JSON / Answer"| LLM

    classDef client fill:#EBF3FF,stroke:#3B82F6,color:#1E3A8A,stroke-width:1.5px
    classDef backend fill:#ECFDF5,stroke:#10B981,color:#065F46,stroke-width:1.5px
    classDef ai fill:#F5F3FF,stroke:#8B5CF6,color:#4C1D95,stroke-width:1.5px
    classDef data fill:#FFFBEB,stroke:#F59E0B,color:#78350F,stroke-width:1.5px
    classDef ext fill:#FEF2F2,stroke:#EF4444,color:#7F1D1D,stroke-width:1.5px

    class DECK,PDF_UI,TUTOR_UI,REVIEW client
    class GATE,PDF_API,TUTOR_API,SRS_API backend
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
    participant API as FastAPI Server
    participant CLS as Page Classifier
    participant RAG as Hybrid RAG
    participant LLM as Gemini API
    participant STORE as PDF Store & Images
    participant DB as SQLite / PostgreSQL

    Note over User,DB: Flow 1 — Local PDF Triage (0 LLM Tokens)
    User->>UI: Upload lecture.pdf
    UI->>API: POST /api/pdf/analyze
    API->>CLS: Inspect text density, math fonts & vector ops
    CLS-->>API: Page classifications (text, formula, diagram, scan, skip)
    API->>STORE: Cache PDF bytes & page metadata (_PDF_STORE)
    API-->>UI: Return page plan
    UI-->>User: Render page selection table

    Note over User,DB: Flow 2 — Hybrid Flashcard Generation
    User->>UI: Confirm selected pages & generate
    UI->>API: POST /api/pdf/generate
    API->>DB: Atomic quota check (BEGIN IMMEDIATE)
    alt Daily quota exceeded
        DB-->>API: Limit reached
        API-->>UI: 429 Too Many Requests
    else Quota available
        DB-->>API: Quota incremented
        API->>STORE: Read cached PDF pages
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
    API->>DB: Atomic quota check (BEGIN IMMEDIATE)
    API->>STORE: Fetch cached PDF pages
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

StudyFlow enforces multi-tenant data isolation at the relational schema level (`users` → `exams` / `decks` → `cards` → `review_logs`), supported identically across SQLite (local/single-node) and PostgreSQL (production) via `core/db.py`:

```mermaid
erDiagram
    USERS ||--o{ EXAMS : owns
    USERS ||--o{ DECKS : owns
    USERS ||--o{ REVIEW_LOGS : logs
    USERS ||--o{ USER_AI_USAGE : tracks
    EXAMS ||--o{ DECKS : groups
    DECKS ||--o{ CARDS : contains
    CARDS ||--o{ REVIEW_LOGS : records

    USERS {
        int id PK
        string username UK
        string password_hash
        datetime created_at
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
        int user_id FK
        int card_id FK
        int deck_id FK
        int rating
        string reviewed_on
    }
    USER_AI_USAGE {
        int user_id PK,FK
        string day PK
        int count
    }
```

---

## 4. Core Component Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `server.py` | FastAPI entry point, bearer token verification, per-user & PDF ownership checks, TTL session cleanup, atomic quota enforcement, and static SPA/image serving. |
| `ai/page_classifier.py` | Local heuristic triage using PyMuPDF (character count, vector drawing ops, math Unicode/font detection) to skip junk slides and route pages. |
| `ai/llm.py` | Gemini API wrapper supporting multi-key round-robin rotation, RPM rate pacing, automatic fallback model switching, and recursive JSON card parsing. |
| `ai/rag.py` | Page-aware text chunking (`750` chars, `120` overlap), BM25 + Dense embedding scoring (with TF-IDF n-gram fallback), and Reciprocal Rank Fusion (RRF). |
| `core/db.py` | Dual-backend database layer (SQLite & PostgreSQL) with parameterized queries, tenant-scoped CRUD, and thread-safe atomic quota updates. |
| `core/sm2.py` | Pure implementation of the SuperMemo-2 (SM-2) spaced repetition algorithm. |

---

## 5. Key Architectural Trade-offs

* **Heuristic Triage over VLM-for-All:** Running a local PyMuPDF classifier (`~255ms`) before calling Gemini sacrifices ~1% edge-case recall on hybrid layouts in exchange for cutting input tokens by **~59.8%** and API calls by **~69.2%**.
* **SQLite/PostgreSQL Dual Adapter without Heavy ORM:** Keeping raw parameterized SQL in `core/db.py` eliminates ORM overhead and enables zero-config local execution (`data/study.db`) while remaining compatible with Neon PostgreSQL in production.
* **Single-Container Deployment:** Serving the built React bundle directly from FastAPI avoids split-origin CORS latency and fits cleanly within free-tier cloud hosting limits.