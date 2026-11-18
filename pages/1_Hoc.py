from html import escape

import streamlit as st

from core.quotes import quote_of_the_day


def render_quote_footer() -> None:
    q = quote_of_the_day()
    line = f"“{escape(q['text'])}”"
    if q.get("author"):
        line += f" — {escape(q['author'])}"
    st.markdown(
        f"<div style='text-align:center; color:gray; font-size:0.85rem; "
        f"margin-top:3rem;'>{line}</div>",
        unsafe_allow_html=True,
    )


st.title("Học")
st.info("Phần học flashcard sẽ làm ở giai đoạn 3.")

# Giai đoạn 3: đặt phần học flashcard ở đây, phía trên footer

render_quote_footer()