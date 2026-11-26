from datetime import datetime, time
import streamlit as st
from core.countdown import status_color, time_left
from core.db import (
    add_exam,
    delete_exam,
    get_exam_card_stats,
    get_overview_stats,
    list_decks,
    list_exams,
)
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
        if st.button("🗑️", key=f"del_{exam.id}", help="Xóa kỳ thi"):
            delete_exam(exam.id)
            st.rerun()


st.title("Home")

exams = list_exams()
decks = list_decks()
stats = get_overview_stats()
now = datetime.now()
upcoming = [e for e in exams if e.exam_datetime > now]
past = [e for e in exams if e.exam_datetime <= now]

# ---- Tổng quan học tập hôm nay ----
m1, m2, m3, m4 = st.columns(4)
m1.metric("Thẻ đến hạn hôm nay", stats["due_today"])
m2.metric("Đã ôn hôm nay", stats["reviewed_today"])
m3.metric("Chuỗi học (Streak)", f"{stats['streak']} ngày")
m4.metric("Đã thuộc / Tổng thẻ", f"{stats['mastered_cards']} / {stats['total_cards']}")

# ---- Gợi ý thông minh theo kỳ thi gần nhất ----
if upcoming:
    nearest = upcoming[0]
    ex_stats = get_exam_card_stats(nearest.id)
    d_left, h_left, _ = time_left(nearest.exam_datetime, now=now)

    with st.container(border=True):
        c_msg, c_btn = st.columns([4, 1], vertical_alignment="center")
        if ex_stats["total"] == 0:
            c_msg.markdown(
                f"🎯 **Môn thi gần nhất: {nearest.name}** (còn {d_left} ngày {h_left} giờ) — "
                "chưa có deck thẻ nào gắn với môn này."
            )
            if c_btn.button("Tạo thẻ ngay", use_container_width=True):
                st.switch_page("pages/4_Tao_tu_PDF.py")
        else:
            c_msg.markdown(
                f"🎯 **Môn thi gần nhất: {nearest.name}** (còn {d_left} ngày {h_left} giờ) — "
                f"còn **{ex_stats['unlearned']}** thẻ chưa thuộc "
                f"(**{ex_stats['due']}** thẻ đến hạn hôm nay / tổng {ex_stats['total']} thẻ)."
            )
            exam_decks = [d for d in decks if d.exam_id == nearest.id and d.due_count > 0]
            target_deck_id = exam_decks[0].id if exam_decks else None
            if c_btn.button(
                "Học ngay",
                type="primary",
                use_container_width=True,
                disabled=(stats["due_today"] == 0),
            ):
                st.session_state["jump_to_deck"] = target_deck_id
                st.switch_page("pages/1_Hoc.py")
elif stats["due_today"] > 0:
    with st.container(border=True):
        c_msg, c_btn = st.columns([4, 1], vertical_alignment="center")
        c_msg.markdown(f"📚 Hôm nay bạn có **{stats['due_today']}** thẻ đến hạn cần ôn tập.")
        if c_btn.button("Học ngay", type="primary", use_container_width=True):
            st.session_state["jump_to_deck"] = None
            st.switch_page("pages/1_Hoc.py")

st.divider()

# ---- Danh sách kỳ thi ----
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