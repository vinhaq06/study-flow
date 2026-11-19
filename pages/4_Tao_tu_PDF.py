import hashlib

import pandas as pd
import streamlit as st

from ai.llm import LLMError, generate_cards
from ai.pdf_reader import extract_pages, group_pages, strip_repeated_lines
from core.db import add_card, list_cards, list_decks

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
    st.caption("Tài liệu được gửi cho Gemini. Bản miễn phí của Google có thể dùng nội dung gửi lên để cải thiện sản phẩm, nên đừng dùng tài liệu nhạy cảm.")
    st.stop()

data = uploaded.getvalue()
file_key = hashlib.md5(data).hexdigest()[:12]


@st.cache_data(show_spinner="Đang đọc PDF...")
def read_pdf(pdf_bytes: bytes):
    return strip_repeated_lines(extract_pages(pdf_bytes))


pages = read_pdf(data)
skipped = [p.number for p in pages if p.is_empty]
st.write(f"**{len(pages)}** trang, đọc được chữ ở **{len(pages) - len(skipped)}** trang.")
if skipped:
    st.warning(
        "Bỏ qua các trang ít chữ (bìa, sơ đồ hoặc ảnh): "
        + ", ".join(map(str, skipped))
        + ". Phần hình và công thức sẽ làm ở giai đoạn 4b."
    )

size = st.slider("Số trang gom thành một nhóm", 2, 6, 4, help="Gom nhiều trang để model có đủ ngữ cảnh, thẻ sẽ có nghĩa hơn.")
groups = group_pages(pages, size=size)
if not groups:
    st.error("Không có chữ nào để tạo thẻ. File này có thể là bản scan hoặc toàn hình.")
    st.stop()

idx = st.selectbox("Chọn nhóm trang", options=range(len(groups)), format_func=lambda i: groups[i].label)
group = groups[idx]
with st.expander("Xem văn bản đã trích"):
    st.text(group.text)

max_cards = st.slider("Số thẻ tối đa", 3, 12, 8)
cache_key = f"{file_key}_{size}_{idx}"
editor_key = f"editor_{cache_key}"
store = st.session_state.setdefault("generated", {})

if st.button("Sinh thẻ bằng AI", type="primary"):
    try:
        with st.spinner("Gemini đang đọc và tạo thẻ..."):
            cards = generate_cards(group.text, max_cards)
    except LLMError as err:
        st.error(str(err))
    else:
        store[cache_key] = pd.DataFrame(
            {
                "Chọn": [True] * len(cards),
                "Mặt trước": [c["front"] for c in cards],
                "Mặt sau": [c["back"] for c in cards],
            }
        )
        st.session_state.pop(editor_key, None)

df = store.get(cache_key)
if df is not None:
    st.subheader("Duyệt và sửa thẻ")
    st.caption("Sửa trực tiếp trong bảng, bỏ tick thẻ không muốn lưu. Có thể thêm hoặc xóa dòng.")
    edited = st.data_editor(
        df,
        key=editor_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Chọn": st.column_config.CheckboxColumn(width="small"),
            "Mặt trước": st.column_config.TextColumn(width="large"),
            "Mặt sau": st.column_config.TextColumn(width="large"),
        },
    )
    chosen = edited[edited["Chọn"] == True]  # noqa: E712

    if st.button(f"Lưu {len(chosen)} thẻ vào deck", disabled=chosen.empty):
        def clean(v) -> str:
            return "" if pd.isna(v) else str(v).strip()

        existing = {c.front.strip().lower() for c in list_cards(deck_id)}
        saved = duplicates = 0
        for _, row in chosen.iterrows():
            front, back = clean(row["Mặt trước"]), clean(row["Mặt sau"])
            if not front or not back:
                continue
            if front.lower() in existing:
                duplicates += 1
                continue
            add_card(deck_id, front, back)
            existing.add(front.lower())
            saved += 1

        store.pop(cache_key, None)
        st.session_state.pop(editor_key, None)
        note = f" (bỏ qua {duplicates} thẻ trùng mặt trước)" if duplicates else ""
        st.session_state["flash"] = f"Đã lưu {saved} thẻ vào “{by_id[deck_id].label}”{note}."
        st.rerun()