from pathlib import Path
import streamlit as st
from core.db import (
    add_card,
    add_deck,
    delete_card,
    delete_deck,
    list_cards,
    list_decks,
    list_exams,
    update_card,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

st.title("Tạo thẻ")

if msg := st.session_state.pop("flash", None):
    st.success(msg)

decks = list_decks()
exams = list_exams()

# ---- Tạo deck ----
with st.expander("Tạo deck mới", expanded=not decks):
    exam_names = {e.id: e.name for e in exams}
    with st.form("add_deck", clear_on_submit=True):
        deck_name = st.text_input("Tên deck", placeholder="Ví dụ: Chương 1 - Linear Regression")
        exam_id = st.selectbox(
            "Thuộc kỳ thi",
            options=[None, *exam_names],
            format_func=lambda i: "Không gắn kỳ thi" if i is None else exam_names[i],
        )
        if st.form_submit_button("Tạo deck"):
            try:
                add_deck(deck_name, exam_id)
            except ValueError as err:
                st.error(str(err))
            else:
                st.session_state["flash"] = f"Đã tạo deck “{deck_name.strip()}”."
                st.rerun()

if not decks:
    st.info("Tạo deck đầu tiên ở trên để bắt đầu thêm thẻ.")
    st.stop()

# ---- Chọn deck ----
by_id = {d.id: d for d in decks}
deck_id = st.selectbox(
    "Chọn deck",
    options=list(by_id),
    format_func=lambda i: f"{by_id[i].label} ({by_id[i].card_count} thẻ)",
)

# ---- Thêm thẻ ----
st.subheader("Thêm thẻ")
with st.form("add_card", clear_on_submit=True):
    front = st.text_area("Mặt trước (câu hỏi)", height=100)
    back = st.text_area("Mặt sau (đáp án)", height=100)
    if st.form_submit_button("Lưu thẻ", type="primary"):
        if not front.strip() or not back.strip():
            st.error("Cần nhập cả mặt trước và mặt sau.")
        else:
            add_card(deck_id, front, back)
            st.session_state["flash"] = "Đã lưu thẻ."
            st.rerun()

# ---- Danh sách thẻ ----
cards = list_cards(deck_id)
st.subheader(f"Thẻ trong deck ({len(cards)})")
if not cards:
    st.caption("Deck này chưa có thẻ nào.")

for card in cards:
    title = card.front.replace("\n", " ")
    with st.expander(title if len(title) <= 80 else title[:77] + "..."):
        if card.image_path:
            img_file = PROJECT_ROOT / card.image_path
            if img_file.exists():
                st.image(str(img_file), caption=card.image_path, width=420)
        new_front = st.text_area("Mặt trước", card.front, key=f"front_{card.id}")
        new_back = st.text_area("Mặt sau", card.back, key=f"back_{card.id}")
        if "$" in new_front or "$" in new_back:
            st.caption("Xem trước công thức LaTeX:")
            st.markdown(f"**Hỏi:** {new_front}\n\n**Đáp:** {new_back}")
        c_save, c_del, c_info = st.columns([1, 1, 3], vertical_alignment="center")
        if c_save.button("Lưu", key=f"save_{card.id}"):
            try:
                update_card(card.id, new_front, new_back)
            except ValueError as err:
                st.error(str(err))
            else:
                st.session_state["flash"] = "Đã cập nhật thẻ."
                st.rerun()
        if c_del.button("Xóa", key=f"del_{card.id}"):
            delete_card(card.id)
            st.session_state["flash"] = "Đã xóa thẻ."
            st.rerun()
        c_info.caption(f"Ôn tiếp: {card.next_review:%d/%m/%Y}")

# ---- Xóa deck ----
with st.expander("Xóa deck này"):
    st.warning("Xóa deck sẽ xóa luôn toàn bộ thẻ trong đó, không khôi phục được.")
    confirm = st.checkbox("Mình hiểu, vẫn muốn xóa", key=f"confirm_{deck_id}")
    if st.button("Xóa deck", disabled=not confirm):
        delete_deck(deck_id)
        st.session_state["flash"] = "Đã xóa deck."
        st.rerun()