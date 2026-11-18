from datetime import datetime, time

import streamlit as st

from core.countdown import status_color, time_left
from core.db import add_exam, delete_exam, list_exams
from core.models import Exam


def render_exam(exam: Exam, past: bool = False) -> None:
    days, hours, minutes = time_left(exam.exam_datetime)
    col_info, col_badge, col_del = st.columns([5, 3, 1], vertical_alignment="center")

    with col_info:
        st.markdown(f"**{exam.name}**")
        st.caption(exam.exam_datetime.strftime("%d/%m/%Y %H:%M"))
    with col_badge:
        if past:
            st.badge("Đã thi", color="gray")
        elif days == 0:
            st.badge(f"Còn {hours} giờ {minutes} phút", color=status_color(days))
        else:
            st.badge(f"Còn {days} ngày {hours} giờ", color=status_color(days))
    with col_del:
        if st.button("🗑", key=f"del_{exam.id}", help="Xóa kỳ thi"):
            delete_exam(exam.id)
            st.rerun()


st.title("Home")

exams = list_exams()
now = datetime.now()
upcoming = [e for e in exams if e.exam_datetime > now]
past = [e for e in exams if e.exam_datetime <= now]

st.subheader("Môn thi sắp tới")
if upcoming:
    for exam in upcoming:
        render_exam(exam)
else:
    st.info("Chưa có môn thi nào. Hãy nhập môn thi ở bên dưới.")

with st.expander("Thêm môn thi", expanded=not exams):
    with st.form("add_exam", clear_on_submit=True):
        name = st.text_input("Tên môn")
        c1, c2 = st.columns(2)
        exam_date = c1.date_input("Ngày thi", format="DD/MM/YYYY")
        exam_time = c2.time_input("Giờ thi", value=time(7, 30))
        if st.form_submit_button("Thêm kỳ thi"):
            if not name.strip():
                st.error("Không hợp lệ. Vui lòng nhập tên môn thi trước.")
            else:
                add_exam(name, datetime.combine(exam_date, exam_time))
                st.rerun()

if past:
    with st.expander(f"Đã qua ({len(past)})"):
        for exam in reversed(past):
            render_exam(exam, past=True)