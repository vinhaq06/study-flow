import hashlib
import math
from pathlib import Path
import pandas as pd
import streamlit as st
from ai.llm import LLMError, generate_cards, generate_cards_from_image
from ai.page_classifier import PAGE_TYPE_LABELS, analyze_pdf, render_page_png
from ai.pdf_reader import PageText, group_pages
from core.db import add_card, list_cards, list_decks

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = PROJECT_ROOT / "data" / "images"

st.title("Tạo thẻ từ PDF")

if msg := st.session_state.pop("flash", None):
    st.success(msg)

decks = list_decks()
if not decks:
    st.info("Cần có deck trước. Tạo deck ở trang Tạo thẻ.")
    st.stop()

by_id = {d.id: d for d in decks}
deck_id = st.selectbox("Lưu vào deck", options=list(by_id), format_func=lambda i: by_id[i].label)

uploaded = st.file_uploader("Chọn file PDF (slide, giáo trình)", type="pdf")
if uploaded is None:
    st.caption(
        "Tài liệu được gửi cho Gemini. Bản miễn phí của Google có thể dùng nội dung gửi lên "
        "để cải thiện sản phẩm, nên đừng dùng tài liệu nhạy cảm."
    )
    st.stop()

data = uploaded.getvalue()
file_key = hashlib.md5(data).hexdigest()[:12]


@st.cache_data(show_spinner="Đang phân tích cấu trúc PDF...")
def cached_analyze(pdf_bytes: bytes):
    return analyze_pdf(pdf_bytes)


@st.cache_data(show_spinner=False)
def cached_render_png(pdf_bytes: bytes, page_num: int) -> bytes:
    return render_page_png(pdf_bytes, page_num, dpi=150)


page_infos = cached_analyze(data)
st.write(f"Tổng cộng **{len(page_infos)}** trang đã được phân loại tự động (không tốn quota).")

# ---- Bước 1: Bảng phân loại & chọn trang ----
st.subheader("1. Phân loại và chọn trang cần sinh thẻ")
st.caption("Bạn có thể đổi loại trang hoặc tick/bỏ tick trước khi gọi AI.")

plan_df = pd.DataFrame(
    {
        "Sinh thẻ": [p.selected for p in page_infos],
        "Trang": [p.number for p in page_infos],
        "Loại trang": [p.page_type for p in page_infos],
        "Ký tự": [p.char_count for p in page_infos],
        "Ảnh / Vector": [f"{p.num_images} / {p.num_drawings}" for p in page_infos],
        "Trích đoạn": [p.text.replace("\n", " ")[:90] for p in page_infos],
    }
)

edited_plan = st.data_editor(
    plan_df,
    key=f"plan_{file_key}",
    hide_index=True,
    width="stretch",
    disabled=["Trang", "Ký tự", "Ảnh / Vector", "Trích đoạn"],
    column_config={
        "Sinh thẻ": st.column_config.CheckboxColumn(width="small"),
        "Trang": st.column_config.NumberColumn(width="small"),
        "Loại trang": st.column_config.SelectboxColumn(
            options=list(PAGE_TYPE_LABELS.keys()),
            format_func=lambda k: PAGE_TYPE_LABELS[k],
            required=True,
            width="medium",
        ),
        "Ký tự": st.column_config.NumberColumn(width="small"),
        "Ảnh / Vector": st.column_config.TextColumn(width="small"),
        "Trích đoạn": st.column_config.TextColumn(width="large"),
    },
)

with st.expander("Xem trước nội dung / hình ảnh một trang bất kỳ"):
    preview_num = st.number_input(
        "Số trang cần xem", min_value=1, max_value=len(page_infos), value=1, step=1
    )
    info = page_infos[int(preview_num) - 1]
    c_img, c_txt = st.columns(2)
    c_img.image(cached_render_png(data, info.number), caption=f"Trang {info.number}")
    c_txt.text_area(
        "Văn bản đã trích & lọc header/footer",
        value=info.text or "(Trang không có text)",
        height=320,
        disabled=True,
    )

# ---- Bước 2: Cấu hình & Ước tính quota ----
st.subheader("2. Cấu hình sinh thẻ")
c1, c2, c3 = st.columns(3)
group_size = c1.slider("Gom nhóm trang chữ", 2, 6, 4)
max_cards_text = c2.slider("Số thẻ tối đa / nhóm chữ", 3, 12, 8)
max_cards_img = c3.slider("Số thẻ tối đa / trang hình", 1, 6, 3)

active_rows = edited_plan[
    (edited_plan["Sinh thẻ"] == True) & (edited_plan["Loại trang"] != "skip")  # noqa: E712
]
text_rows = active_rows[active_rows["Loại trang"] == "text"]
visual_rows = active_rows[active_rows["Loại trang"].isin(["diagram", "formula", "scan"])]

est_text_reqs = math.ceil(len(text_rows) / group_size) if not text_rows.empty else 0
est_img_reqs = len(visual_rows)
st.caption(
    f"Dự kiến gọi Gemini: **{est_text_reqs}** request nhóm chữ "
    f"+ **{est_img_reqs}** request trang hình/công thức/scan "
    f"= **{est_text_reqs + est_img_reqs}** request."
)

# ---- Bước 3: Gọi AI sinh thẻ ----
store_key = f"gen_v2_{file_key}"
editor_key = f"cards_editor_{file_key}"
store = st.session_state.setdefault("generated_v2", {})

if st.button(
    "Sinh thẻ cho các trang đã chọn",
    type="primary",
    disabled=active_rows.empty,
):
    generated_rows: list[dict] = []
    errors: list[str] = []
    total_steps = est_text_reqs + est_img_reqs
    progress = st.progress(0, text="Đang chuẩn bị...")
    step = 0

    # 3a. Xử lý các trang nhiều chữ theo nhóm
    if not text_rows.empty:
        selected_text_nums = set(text_rows["Trang"].astype(int).tolist())
        text_pages = [
            PageText(p.number, p.text)
            for p in page_infos
            if p.number in selected_text_nums
        ]
        groups = group_pages(text_pages, size=group_size)
        for g in groups:
            step += 1
            progress.progress(
                min(step / max(total_steps, 1), 1.0),
                text=f"Đang xử lý nhóm chữ {g.label}...",
            )
            try:
                cards = generate_cards(g.text, max_cards=max_cards_text)
            except LLMError as err:
                errors.append(f"{g.label}: {err}")
            else:
                for c in cards:
                    generated_rows.append(
                        {
                            "Chọn": True,
                            "Nguồn": g.label.split(" (")[0],
                            "Mặt trước": c["front"],
                            "Mặt sau": c["back"],
                            "Ảnh đính kèm": "",
                        }
                    )

    # 3b. Xử lý từng trang sơ đồ / công thức / scan
    for _, r in visual_rows.iterrows():
        p_num = int(r["Trang"])
        p_type = str(r["Loại trang"])
        step += 1
        progress.progress(
            min(step / max(total_steps, 1), 1.0),
            text=f"Đang đọc ảnh Trang {p_num} ({PAGE_TYPE_LABELS[p_type]})...",
        )
        try:
            png_bytes = cached_render_png(data, p_num)
            cards = generate_cards_from_image(
                png_bytes, page_num=p_num, page_type=p_type, max_cards=max_cards_img
            )
        except LLMError as err:
            errors.append(f"Trang {p_num}: {err}")
            continue

        rel_img_path = ""
        if p_type == "diagram" and cards:
            IMAGES_DIR.mkdir(parents=True, exist_ok=True)
            img_file = IMAGES_DIR / f"{file_key}_p{p_num}.png"
            img_file.write_bytes(png_bytes)
            rel_img_path = f"data/images/{file_key}_p{p_num}.png"

        for c in cards:
            generated_rows.append(
                {
                    "Chọn": True,
                    "Nguồn": f"Trang {p_num}",
                    "Mặt trước": c["front"],
                    "Mặt sau": c["back"],
                    "Ảnh đính kèm": rel_img_path,
                }
            )

    progress.empty()
    for err in errors:
        st.error(err)

    if generated_rows:
        store[store_key] = pd.DataFrame(generated_rows)
        st.session_state.pop(editor_key, None)

# ---- Bước 4: Duyệt, sửa và lưu vào deck ----
df = store.get(store_key)
if df is not None:
    st.subheader("3. Duyệt và sửa thẻ trước khi lưu")
    st.caption(
        "Công thức LaTeX dùng cú pháp $...$ hoặc $$...$$. "
        "Các thẻ từ trang Sơ đồ tự động gắn kèm ảnh slide ở mặt trước."
    )
    edited = st.data_editor(
        df,
        key=editor_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Chọn": st.column_config.CheckboxColumn(width="small"),
            "Nguồn": st.column_config.TextColumn(width="small", disabled=True),
            "Mặt trước": st.column_config.TextColumn(width="large"),
            "Mặt sau": st.column_config.TextColumn(width="large"),
            "Ảnh đính kèm": st.column_config.TextColumn(width="small"),
        },
    )

    chosen = edited[edited["Chọn"] == True]  # noqa: E712
    if st.button(f"Lưu {len(chosen)} thẻ vào deck", type="primary", disabled=chosen.empty):
        def clean(v) -> str:
            return "" if pd.isna(v) else str(v).strip()

        existing = {c.front.strip().lower() for c in list_cards(deck_id)}
        saved = duplicates = 0
        for _, row in chosen.iterrows():
            front, back = clean(row["Mặt trước"]), clean(row["Mặt sau"])
            img_path = clean(row.get("Ảnh đính kèm", ""))
            if not front or not back:
                continue
            if front.lower() in existing:
                duplicates += 1
                continue
            add_card(deck_id, front, back, image_path=img_path or None)
            existing.add(front.lower())
            saved += 1

        store.pop(store_key, None)
        st.session_state.pop(editor_key, None)
        note = f" (bỏ qua {duplicates} thẻ trùng mặt trước)" if duplicates else ""
        st.session_state["flash"] = f"Đã lưu {saved} thẻ vào “{by_id[deck_id].label}”{note}."
        st.rerun()