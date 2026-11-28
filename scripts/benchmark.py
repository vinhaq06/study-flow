"""
Benchmark đo hiệu năng & mức tiết kiệm token của StudyFlow PDF Pipeline.

Cách chạy:
1. Đo nhanh cấu trúc & ước tính token (không tốn quota):
   python scripts/benchmark.py path/to/slide.pdf

2. Chạy đo thực tế với Gemini API (tính token thật từ usage_metadata & latency):
   python scripts/benchmark.py path/to/slide.pdf --live
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env")

import pymupdf as fitz
from google import genai
from google.genai import types

from ai.page_classifier import analyze_pdf, render_page_png
from ai.prompts import SYSTEM_PROMPT, get_language_instruction

# Ước tính chuẩn cho Gemini Multimodal: 1 ảnh slide ~ 258–1032 tokens tùy độ phân giải, ~4 chars = 1 token text
EST_IMAGE_TOKENS = 768
EST_SYSTEM_PROMPT_TOKENS = len(SYSTEM_PROMPT) // 4


def estimate_tokens_from_text(text: str) -> int:
    return max(1, len(text) // 4)


def run_benchmark(pdf_path: Path, live: bool = False, max_live_pages: int = 12):
    if not pdf_path.exists():
        print(f"[Lỗi] Không tìm thấy file: {pdf_path}")
        sys.exit(1)

    pdf_bytes = pdf_path.read_bytes()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)
    doc.close()

    print(f"\n=== BENCHMARK PDF: {pdf_path.name} ({total_pages} trang) ===\n")

    # 1. Đo tốc độ phân loại trang cục bộ (Local Heuristic + Xref Deduplication)
    t0 = time.perf_counter()
    pages = analyze_pdf(pdf_bytes)
    classify_ms = (time.perf_counter() - t0) * 1000

    counts = {"text": 0, "diagram": 0, "formula": 0, "scan": 0, "skip": 0}
    for p in pages:
        counts[p.page_type] = counts.get(p.page_type, 0) + 1

    active_pages = [p for p in pages if p.page_type != "skip"]
    text_pages = [p for p in active_pages if p.page_type == "text"]
    vision_pages = [p for p in active_pages if p.page_type in ("diagram", "formula", "scan")]

    # Tính số batch theo cấu hình thực tế của StudyFlow (text <= 6000 chars / 4 trang; vision = 3 trang/batch)
    text_batches = []
    cur_batch, cur_chars = [], 0
    for p in text_pages:
        t_len = len(p.text.strip())
        if cur_batch and (len(cur_batch) >= 4 or cur_chars + t_len > 6000):
            text_batches.append(cur_batch)
            cur_batch, cur_chars = [], 0
        cur_batch.append(p)
        cur_chars += t_len
    if cur_batch:
        text_batches.append(cur_batch)

    vision_batches = [vision_pages[i : i + 3] for i in range(0, len(vision_pages), 3)]

    # 2. So sánh số lượng API calls & Input Tokens (Naive Per-Page Vision vs StudyFlow Pipeline)
    naive_calls = total_pages
    optimized_calls = len(text_batches) + len(vision_batches)

    naive_input_tokens = total_pages * (EST_SYSTEM_PROMPT_TOKENS + EST_IMAGE_TOKENS + 120)
    opt_text_tokens = sum(
        EST_SYSTEM_PROMPT_TOKENS + estimate_tokens_from_text("\n".join(p.text for p in b)) + 100
        for b in text_batches
    )
    opt_vision_tokens = sum(
        EST_SYSTEM_PROMPT_TOKENS + len(b) * (EST_IMAGE_TOKENS + 40) + 120
        for b in vision_batches
    )
    optimized_input_tokens = opt_text_tokens + opt_vision_tokens

    call_reduction_pct = (1 - optimized_calls / max(1, naive_calls)) * 100
    token_reduction_pct = (1 - optimized_input_tokens / max(1, naive_input_tokens)) * 100

    print("1. PHÂN LOẠI TRANG CỤC BỘ (LOCAL TRIAGE)")
    print(f"   - Thời gian phân tích {total_pages} trang : {classify_ms:.1f} ms")
    print(f"   - Phân bố trang : Text={counts['text']}, Diagram={counts['diagram']}, "
          f"Formula={counts['formula']}, Scan={counts['scan']}, Skip (rác/mục lục)={counts['skip']}")
    print(f"   - Tỷ lệ lọc bỏ trang không cần gọi AI : {counts['skip'] / max(1, total_pages) * 100:.1f}%\n")

    print("2. SO SÁNH KIẾN TRÚC (NAIVE VISION vs. STUDYFLOW HYBRID BATCHING)")
    print(f"   - Số lần gọi LLM (API Requests) : {naive_calls} -> {optimized_calls} (Giảm {call_reduction_pct:.1f}%)")
    print(f"   - Ước tính Input Tokens         : ~{naive_input_tokens:,} -> ~{optimized_input_tokens:,} (Giảm {token_reduction_pct:.1f}%)\n")

    # 3. Chạy Live Benchmark với Gemini API thật (nếu bật --live)
    live_stats = None
    if live:
        raw_keys = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEYS") or ""
        api_key = raw_keys.split(",")[0].strip()
        if not api_key:
            print("[Cảnh báo] Thiếu GEMINI_API_KEY trong .env, bỏ qua bước đo --live.")
        else:
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            client = genai.Client(api_key=api_key)
            sample_pages = active_pages[:max_live_pages]
            print(f"3. ĐO THỰC TẾ TRÊN GEMINI API ({model_name} - {len(sample_pages)} trang đầu)...")

            t_opt_start = time.perf_counter()
            opt_real_prompt_tokens = 0
            opt_real_out_tokens = 0

            s_text = [p for p in sample_pages if p.page_type == "text"]
            s_vis = [p for p in sample_pages if p.page_type != "text"]

            cfg = types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.3,
            )

            if s_text:
                md = "\n\n".join(f"[Trang {p.number}]\n{p.text}" for p in s_text)
                resp = generate_with_fallback(
                    client,
                    model_name,
                    f"{get_language_instruction('vi_en')}\n\n{md}",
                    cfg,
                )
                if resp.usage_metadata:
                    opt_real_prompt_tokens += resp.usage_metadata.prompt_token_count or 0
                    opt_real_out_tokens += resp.usage_metadata.candidates_token_count or 0

            for idx in range(0, len(s_vis), 3):
                chunk = s_vis[idx : idx + 3]
                parts = []
                for p in chunk:
                    png = render_page_png(pdf_bytes, p.number, dpi=140)
                    parts.append(types.Part.from_bytes(data=png, mime_type="image/png"))
                    parts.append(types.Part(text=f"[Trang {p.number} - {p.page_type}]"))
                parts.append(types.Part(text=f"{get_language_instruction('vi_en')}\nTạo tối đa 3 thẻ/trang."))
                resp = generate_with_fallback(client, model_name, parts, cfg)
                if resp.usage_metadata:
                    opt_real_prompt_tokens += resp.usage_metadata.prompt_token_count or 0
                    opt_real_out_tokens += resp.usage_metadata.candidates_token_count or 0

            opt_elapsed = time.perf_counter() - t_opt_start

            # Đo 1 trang ảnh đơn lẻ để ngoại suy thời gian & token của Naive Baseline
            t_single = time.perf_counter()
            p0 = sample_pages[0]
            png0 = render_page_png(pdf_bytes, p0.number, dpi=140)
            resp0 = generate_with_fallback(
                client,
                model_name,
                [
                    types.Part.from_bytes(data=png0, mime_type="image/png"),
                    types.Part(text=f"{get_language_instruction('vi_en')}\nTạo tối đa 3 thẻ từ trang này."),
                ],
                cfg,
            )
            single_latency = time.perf_counter() - t_single
            single_prompt_tok = (resp0.usage_metadata.prompt_token_count or 0) if resp0.usage_metadata else 900

            est_naive_latency = single_latency * len(sample_pages)
            est_naive_prompt_tok = single_prompt_tok * len(sample_pages)

            real_tok_save = (1 - opt_real_prompt_tokens / max(1, est_naive_prompt_tok)) * 100
            real_time_save = (1 - opt_elapsed / max(0.01, est_naive_latency)) * 100

            live_stats = (
                est_naive_prompt_tok,
                opt_real_prompt_tokens,
                real_tok_save,
                est_naive_latency,
                opt_elapsed,
                real_time_save,
            )
            print(f"   - Token đầu vào thực tế : {est_naive_prompt_tok:,} (Naive) vs {opt_real_prompt_tokens:,} (Optimized) -> Giảm {real_tok_save:.1f}%")
            print(f"   - Thời gian xử lý       : {est_naive_latency:.2f}s (Naive) vs {opt_elapsed:.2f}s (Optimized) -> Nhanh hơn {real_time_save:.1f}%\n")

    # 4. In sẵn bảng Markdown để copy thẳng vào README.md
    print("=== MARKDOWN TABLE CHO README.MD ===\n")
    print("| Chỉ số đánh giá (Benchmark) | Naive Per-Page Vision | StudyFlow Pipeline | Mức cải thiện |")
    print("| :--- | :---: | :---: | :---: |")
    print(f"| Phân loại & lọc trang rác cục bộ | Không (gửi 100% trang) | Lọc {counts['skip']}/{total_pages} trang trong {classify_ms:.0f}ms | **-{counts['skip'] / max(1, total_pages) * 100:.0f}%** trang thừa |")
    print(f"| Số lượng LLM API Requests | {naive_calls} requests | {optimized_calls} batched requests | **-{call_reduction_pct:.1f}%** RPM |")
    if live_stats:
        nt, ot, ts, nl, ol, ls = live_stats
        print(f"| Input Tokens tiêu thụ (đo thực tế) | ~{nt:,} tokens | {ot:,} tokens | **-{ts:.1f}%** tokens |")
        print(f"| Tổng thời gian xử lý (End-to-End) | ~{nl:.1f}s | {ol:.1f}s | **-{ls:.1f}%** latency |")
    else:
        print(f"| Input Tokens tiêu thụ (ước tính) | ~{naive_input_tokens:,} tokens | ~{optimized_input_tokens:,} tokens | **-{token_reduction_pct:.1f}%** tokens |")
    print()

def generate_with_fallback(client, primary_model: str, contents, config):
    candidates = list(dict.fromkeys([primary_model, "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.1-flash-lite"]))
    last_err = None
    for m in candidates:
        for attempt in range(2):
            try:
                return client.models.generate_content(model=m, contents=contents, config=config)
            except Exception as err:
                last_err = err
                if "503" in str(err) or "429" in str(err):
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
    raise last_err


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark StudyFlow PDF Pipeline")
    parser.add_argument("pdf", type=Path, help="Đường dẫn tới file PDF slide cần đo")
    parser.add_argument("--live", action="store_true", help="Gọi Gemini API thật để đo token & latency thực tế")
    parser.add_argument("--max-pages", type=int, default=12, help="Số trang tối đa chạy khi bật --live (mặc định: 12)")
    args = parser.parse_args()
    run_benchmark(args.pdf, live=args.live, max_live_pages=args.max_pages)