from html import escape
from pathlib import Path
import streamlit as st
from core.db import get_card, get_due_cards, list_decks, save_review
from core.models import Card
from core.quotes import quote_of_the_day
from core.sm2 import Rating, review

PROJECT_ROOT = Path(__file__).resolve().parent.parent

RATINGS = [
    ("Again", Rating.AGAIN),
    ("Hard", Rating.HARD),
    ("Good", Rating.GOOD),
    ("Easy", Rating.EASY),
]


def render_quote_footer() -> None:
    """Small quote and in middle"""
    q = quote_of_the_day()
    line = f"“{escape(q['text'])}”"
    if q.get("author"):
        line += f" — {escape(q['author'])}"
    st.markdown(
        f"<div style='text-align:center; opacity:0.75; margin-top:2rem; font-size:0.9rem;'>{line}</div>",
        unsafe_allow_html=True,
    )


def load_queue(deck_id: int | None) -> None:
    st.session_state.queue = [c.id for c in get_due_cards(deck_id)]
    st.session_state.show_answer = False


def next_card() -> Card | None:
    queue = st.session_state.queue
    while queue:
        card = get_card(queue[0])
        if card is not None:
            return card
        queue.pop(0)
    return None


def apply_rating(card: Card, rating: Rating) -> None:
    new_state, next_date = review(card.to_state(), rating)
    save_review(card.id, new_state, next_date, rating=rating)
    queue = st.session_state.queue
    queue.pop(0)
    if rating == Rating.AGAIN:
        queue.append(card.id)
    st.session_state.reviewed += 1
    st.session_state.show_answer = False
    st.rerun()


st.title("Học")

decks = list_decks()
if not decks:
    st.info("Chưa có deck nào. Tạo deck và thẻ ở trang Tạo thẻ.")
    render_quote_footer()
    st.stop()

by_id = {d.id: d for d in decks}


def deck_label(i: int | None) -> str:
    if i is None:
        return f"Tất cả deck ({sum(d.due_count for d in decks)} thẻ đến hạn)"
    return f"{by_id[i].label} ({by_id[i].due_count} đến hạn)"


c_pick, c_reload = st.columns([4, 1], vertical_alignment="bottom")
if "jump_to_deck" in st.session_state:
    target = st.session_state.pop("jump_to_deck")
    if target is None or target in by_id:
        st.session_state["hoc_deck_select"] = target

choice = c_pick.selectbox(
    "Chọn deck",
    options=[None, *by_id],
    format_func=deck_label,
    key="hoc_deck_select",
)

if st.session_state.get("study_choice", "unset") != choice:
    st.session_state.study_choice = choice
    st.session_state.reviewed = 0
    load_queue(choice)

if "queue" not in st.session_state:
    load_queue(choice)

if c_reload.button("Tải lại", help="Lấy lại danh sách thẻ đến hạn"):
    load_queue(choice)
    st.rerun()

card = next_card()
if card is None:
    load_queue(choice)
    card = next_card()

if card is None:
    st.success("Hết thẻ đến hạn rồi.")
    if st.session_state.reviewed:
        st.caption(f"Buổi này bạn đã ôn {st.session_state.reviewed} lượt.")
else:
    st.caption(
        f"Còn {len(st.session_state.queue)} thẻ · đã ôn {st.session_state.reviewed} lượt"
    )
    with st.container(border=True):
        st.markdown(card.front)
        if card.image_path:
            img_file = PROJECT_ROOT / card.image_path
            if img_file.exists():
                st.image(str(img_file), use_container_width=True)
        if st.session_state.show_answer:
            st.divider()
            st.markdown(card.back)

    if not st.session_state.show_answer:
        if st.button("Hiện đáp án", type="primary", use_container_width=True):
            st.session_state.show_answer = True
            st.rerun()
    else:
        for col, (name, rating) in zip(st.columns(4), RATINGS):
            if rating == Rating.AGAIN:
                label = f"{name} · lát nữa"
            else:
                days = review(card.to_state(), rating)[0].interval
                label = f"{name} · {days} ngày"
            if col.button(label, key=f"rate_{rating.name}", use_container_width=True):
                apply_rating(card, rating)

render_quote_footer()