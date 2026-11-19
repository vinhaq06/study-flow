import streamlit as st

from core.db import init_db

st.set_page_config(page_title="Study Tool", page_icon="📚")
init_db()

pg = st.navigation(
    [
        st.Page("pages/0_Home.py", title="Home", icon="🏠", default=True),
        st.Page("pages/1_Hoc.py", title="Học", icon="🧠"),
        st.Page("pages/2_Tao_the.py", title="Tạo thẻ", icon="➕"),
        st.Page("pages/3_Thong_ke.py", title="Thống kê", icon="📊"),
        st.Page("pages/4_Tao_tu_PDF.py", title="Tạo từ PDF", icon="📄"),
        st.Page("pages/5_Hoi_bai.py", title="Hỏi bài", icon="💬"),
    ]
)
pg.run()