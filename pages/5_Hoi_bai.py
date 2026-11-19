import os

import streamlit as st

from ai.chat import MAX_CONTEXT_CHARS, MAX_HISTORY, chat
from ai.llm import DEFAULT_MODEL, LLMError
from ai.pdf_reader import extract_pages, pages_to_text, strip_repeated_lines
from core.db import add_card, get_usage, list_decks

st.title("Hỏi bài")

if msg := st.session_state.pop("flash", None):
    st.success(msg)


@st.cache_data(show_spinner="Đang đọc PDF...")
def read_pdf(pdf_bytes: bytes):
    return strip_repeated_lines(extract_pages(pdf_bytes))


@st.dialog("Tạo thẻ từ câu trả lời")
def card_dialog(front: str, back: str) -> None:
    decks = list_decks()
    if not decks:
        st.info("Cần có deck trước. Tạo deck ở trang Tạo thẻ.")
        return
    by_id = {d.id: d for d in decks}
    deck_id = st.selectbox("Lưu vào deck", options=list(by_id), format_func=lambda i: by_id[i].label)
    new_front = st.text_area("Mặt trước (câu hỏi)", front, height=100)
    new_back = st.text_area("Mặt sau (đáp án)", back, height=220)
    st.caption("Câu trả lời của AI có thể sai. Đối chiếu với slide và rút gọn trước khi lưu.")
    if st.button("Lưu thẻ", type="primary"):
        if not new_front.strip() or not new_back.strip():
            st.error("Cần nhập cả mặt trước và mặt sau.")
        else:
            add_card(deck_id, new_front, new_back)
            st.session_state["flash"] = f"Đã lưu thẻ vào “{by_id[deck_id].label}”."
            st.rerun()


# ---- Tài liệu tham khảo (tùy chọn) ----
context = ""
with st.expander("Tài liệu tham khảo (tùy chọn)"):
    uploaded = st.file_uploader("Chọn file PDF để gia sư bám theo", type="pdf")
    if uploaded is not None:
        pages = read_pdf(uploaded.getvalue())
        readable = [p.number for p in pages if not p.is_empty]
        if not readable:
            st.warning("Không đọc được chữ nào trong file này (có thể là bản scan hoặc toàn hình).")
        else:
            if len(readable) == 1:
                lo = hi = readable[0]
            else:
                lo, hi = st.select_slider(
                    "Phạm vi trang", options=readable, value=(readable[0], readable[-1])
                )
            context = pages_to_text(pages, lo, hi)
            st.caption(f"Đang dùng trang {lo}-{hi}, {len(context):,} ký tự.")
            if len(context) > MAX_CONTEXT_CHARS:
                st.warning(
                    f"Quá dài, chỉ {MAX_CONTEXT_CHARS:,} ký tự đầu được gửi đi. "
                    "Thu hẹp phạm vi trang để gia sư thấy đúng phần bạn hỏi."
                )
    st.caption("Tài liệu được gửi kèm mỗi câu hỏi. Bản miễn phí của Google có thể dùng nội dung gửi lên để cải thiện sản phẩm, nên đừng dùng tài liệu nhạy cảm.")

# ---- Thanh trạng thái ----
usage = get_usage()
model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
c_info, c_new = st.columns([4, 1], vertical_alignment="center")
c_info.caption(
    f"Hôm nay đã gọi Gemini {sum(usage.values())} lần, trong đó {usage.get(model, 0)} lần với {model} "
    "(đếm trên máy này, gồm cả sinh thẻ). Hạn mức thật xem trong AI Studio."
)
if c_new.button("Làm mới", help="Bắt đầu cuộc trò chuyện mới"):
    st.session_state.tutor_messages = []
    st.rerun()

# ---- Lịch sử chat ----
messages = st.session_state.setdefault("tutor_messages", [])
if not messages:
    st.caption(f"Hỏi bất cứ điều gì về bài học. Mỗi lần chỉ gửi {MAX_HISTORY} tin gần nhất để tiết kiệm quota.")

for i, m in enumerate(messages):
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m["role"] == "assistant" and st.button("Tạo thẻ từ câu trả lời", key=f"mk_{i}"):
            question = messages[i - 1]["content"] if i > 0 and messages[i - 1]["role"] == "user" else ""
            card_dialog(question, m["content"])

# ---- Câu hỏi mới ----
if prompt := st.chat_input("Hỏi gia sư..."):
    messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Gia sư đang suy nghĩ..."):
                reply = chat(messages, context)
        except LLMError as err:
            messages.pop()  # bỏ câu hỏi lỗi để gửi lại được
            st.error(str(err))
        else:
            messages.append({"role": "assistant", "content": reply})
            st.rerun()