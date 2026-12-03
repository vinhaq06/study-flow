# StudyFlow — Evaluation Protocol, Benchmark & Ablation Report

This document specifies the reproducible evaluation methodology, rubrics, quantitative metrics, and current scope limitations for StudyFlow's **Hybrid PDF Pipeline** and **Hybrid-RAG AI Tutor**.

---

## 1. Benchmark & Evaluation Protocol

To ensure full reproducibility, all automated evaluations separate **deterministic offline checks** from **live Gemini API benchmarks**:

| Parameter | Configuration |
| :--- | :--- |
| **Primary Generation Model** | `gemini-4-hydrogen` (configured via `GEMINI_MODEL`; fallback: `gemini-3.5-flash-lite`) |
| **Judge Model Settings** | `temperature=0.0`, `response_mime_type="application/json"` |
| **Chunking Parameters** | `CHUNK_SIZE = 750` chars, `CHUNK_OVERLAP = 120` chars |
| **Retrieval Fusion** | Reciprocal Rank Fusion (`RRF_K = 60`) combining BM25 (`k1=1.5, b=0.75`) + Dense Cosine (`text-embedding-004` / `gemini-embedding-001`, TF-IDF n-gram offline fallback) |
| **Short-Document Bypass** | Documents `<= 14,000` characters pass full page-tagged context directly without chunk truncation |
| **Machine-Readable Artifact** | [`scripts/evaluation_report.json`](../scripts/evaluation_report.json) |

### Reproduction Commands

```bash
# 1. Offline RAG Retrieval Ablation (0 API quota, outputs scripts/evaluation_report.json)
python scripts/retrieval_ablation.py

# 2. Offline Page Classifier Evaluation (0 API quota, outputs scripts/page_classifier_report.json)
python scripts/page_classifier_eval.py

# 3. Offline Parser & Markdown Normalization Check (0 API quota)
python scripts/eval.py

# 4. Live LLM-as-a-Judge & End-to-End Tutor Groundedness Evaluation
python scripts/eval.py --live
```

---

## 2. RAG Retrieval Evaluation & Ablation (`EXP-01`)

Evaluated on a 16-page multi-topic Computer Science & AI corpus (`>15,000` characters to exercise the chunked `HybridIndex` retrieval path rather than the short-document bypass) across 10 ground-truth queries at `K = 3`:

| Variant | Recall@3 | Precision@3 | MRR@3 | nDCG@3 |
| :--- | :---: | :---: | :---: | :---: |
| **E1: Sparse BM25 Only** | `1.000` | `0.400` | `0.933` | `0.950` |
| **E2: Dense / TF-IDF Cosine Only** | `1.000` | `0.400` | `0.933` | `0.950` |
| **E3: Hybrid RRF (`BM25 + Cosine`)** | **`1.000`** | **`0.400`** | **`0.933`** | **`0.950`** |

### Analytical Takeaways
* **Why `Precision@3` is `0.400` at `Recall@3 = 1.000`:** Most evaluation queries target `1` or `2` ground-truth pages (`1.2` relevant pages on average); retrieving `K = 3` candidate pages therefore yields a theoretical maximum precision of `1.2 / 3.0 = 0.400` while capturing 100% of relevant evidence.
* **Why RRF is Retained over Single Retrievers:** In offline mode (where dense retrieval falls back to n-gram TF-IDF cosine), lexical overlap queries perform identically across `E1–E3`. When live Gemini embeddings (`text-embedding-004` / `gemini-embedding-001`) are active in production, RRF preserves exact keyword/formula matching from BM25 while adding semantic paraphrase recall without requiring score calibration.

---

## 3. Page Classifier Evaluation (`AI01` / `EXP-06`)

Evaluated the zero-token PyMuPDF heuristic classifier (`ai/page_classifier.py`) on a 25-sample stratified ground-truth set across all 5 page classes (`scripts/page_classifier_eval.py`, artifact: [`scripts/page_classifier_report.json`](../scripts/page_classifier_report.json)):

* **Overall Accuracy:** `96.0%` (`24/25`) | **Macro F1:** `0.960`

| Class | Precision | Recall | F1-Score | Support |
| :--- | :---: | :---: | :---: | :---: |
| `text` | `1.000` | `0.800` | `0.889` | 5 |
| `formula` | `1.000` | `1.000` | `1.000` | 5 |
| `diagram` | `0.833` | `1.000` | `0.909` | 5 |
| `scan` | `1.000` | `1.000` | `1.000` | 5 |
| `skip` | `1.000` | `1.000` | `1.000` | 5 |

**Error Analysis:** The single misclassification (`text` → `diagram`) occurs on short text slides (`< 220` chars) wrapped in multi-vector SmartArt borders (`>= 12` drawings). Routing ambiguous visual frames conservatively to Vision prevents diagram information loss at negligible token overhead.

---

## 4. Evaluation Rubrics (Flashcards & RAG Answers)

### A. Flashcard Quality Rubric
1. **JSON & Schema Compliance:** Valid JSON output containing non-empty `front` and `back` fields with case-insensitive deduplication (`ai/llm.py:parse_cards`).
2. **Faithfulness (LLM-as-a-Judge):** Every formula, variable, and definition must trace directly to the source slide without hallucinated claims.
3. **Citation Accuracy:** Every answer must end with an accurate page reference matching `(tr. N)`.
4. **Self-Containedness:** Text-extracted cards must not contain blind visual references (e.g., *"based on the diagram above"*) when no image is attached.

### B. RAG Answer Evaluation Rubric
1. **Groundedness & Faithfulness:** Claims must be supported by retrieved `[Trang N]` context chunks.
2. **Citation Correctness:** Page citations in responses must correspond to the actual pages returned by `retrieve_tutor_context`.
3. **Out-of-Scope Refusal:** Questions whose evidence is absent from the uploaded PDF must trigger an explicit refusal rather than fabricated citations.

---

## 5. End-to-End Preliminary Benchmark & LLM Judge Summary

* **PDF Pipeline Efficiency (`scripts/benchmark.py --live`, 13-page deck):**
  * Local PyMuPDF classifier filtered `2/13` non-content pages in `255ms` (`0` tokens).
  * Reduced LLM requests from `13` to `4` (**`-69.2%`**), input tokens from `~23,166` to `9,312` (**`-59.8%`**), and end-to-end latency from `~93.5s` to `33.9s` (**`-63.8%`**).
* **Live LLM-as-a-Judge & Tutor Evaluation (`scripts/eval.py --live`):**
  * **5/5 (`100.0%`)** across Flashcard Schema Compliance, Faithfulness, Page Citation Accuracy, Self-Contained Question Rate, and Tutor Out-of-Scope Refusal Accuracy.

---

## 6. Known Limitations & Future Work

* **Compact Evaluation Sample Size:** Current live benchmarks and LLM-as-a-Judge runs use compact evaluation sets (13-page deck and 5-sample multi-topic suites) and should be interpreted as preliminary baselines rather than large-scale statistical guarantees.
* **Planned Extensions:** Expanding ground-truth evaluation datasets to 100+ annotated queries (`EV01–EV03`), adding human-vs-LLM judge inter-annotator agreement (`X03`), and benchmarking scanned/OCR-heavy PDFs (`AI02`).