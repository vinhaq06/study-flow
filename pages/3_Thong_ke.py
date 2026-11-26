from datetime import date
import pandas as pd
import streamlit as st
from core.backup import export_cards_csv, import_cards_csv
from core.db import (
    DB_PATH,
    get_overview_stats,
    get_review_counts_by_day,
    get_usage,
    list_decks,
)

st.title("Thống kê & Sao lưu")

stats = get_overview_stats()

# ---- Chỉ số tổng quan ----
c1, c2, c3, c4 = st.columns(4)
c1.metric("Chuỗi học (Streak)", f"{stats['streak']} ngày")
c2.metric("Đã ôn hôm nay", f"{stats['reviewed_today']} lượt")
c3.metric("Đến hạn hôm nay", f"{stats['due_today']} thẻ")
c4.metric("Đã thuộc / Tổng", f"{stats['mastered_cards']} / {stats['total_cards']}")

# ---- Biểu đồ lượt ôn 14 ngày gần nhất ----
st.subheader("Lượt ôn tập 14 ngày gần nhất")
daily = get_review_counts_by_day(days=14)
chart_df = pd.DataFrame(
    {
        "Ngày": [d.strftime("%d/%m") for d, _ in daily],
        "Số lượt ôn": [cnt for _, cnt in daily],
    }
).set_index("Ngày")
st.bar_chart(chart_df)

# ---- Tiến độ theo từng Deck ----
st.subheader("Tiến độ theo Deck")
decks = list_decks()
if decks:
    deck_df = pd.DataFrame(
        [
            {
                "Deck": d.label,
                "Tổng thẻ": d.card_count,
                "Đến hạn": d.due_count,
                "Đã ôn xong hôm nay": max(0, d.card_count - d.due_count),
            }
            for d in decks
        ]
    )
    st.dataframe(deck_df, hide_index=True, width="stretch")
else:
    st.caption("Chưa có deck nào.")

# ---- Quota Gemini hôm nay ----
usage = get_usage()
if usage:
    st.caption(
        "Lượt gọi Gemini hôm nay: "
        + ", ".join(f"{model}: {cnt}" for model, cnt in usage.items())
    )

st.divider()

# ---- Sao lưu & Khôi phục dữ liệu ----
st.subheader("Sao lưu & Khôi phục (CSV / SQLite)")
col_exp, col_imp = st.columns(2)

with col_exp:
    st.markdown("**Xuất dữ liệu dự phòng**")
    csv_data = export_cards_csv()
    st.download_button(
        label="⬇️ Tải file CSV (toàn bộ thẻ + tiến độ SM-2)",
        data=csv_data.encode("utf-8"),
        file_name=f"flashcards_backup_{date.today().isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
    )
    if DB_PATH.exists():
        st.download_button(
            label="⬇️ Tải file SQLite gốc (study.db)",
            data=DB_PATH.read_bytes(),
            file_name=f"study_{date.today().isoformat()}.db",
            mime="application/octet-stream",
            use_container_width=True,
        )

with col_imp:
    st.markdown("**Khôi phục từ file CSV**")
    uploaded_csv = st.file_uploader("Chọn file CSV đã export trước đó", type=["csv"])
    if uploaded_csv is not None:
        if st.button("Nhập thẻ từ CSV", type="primary", use_container_width=True):
            try:
                raw_text = uploaded_csv.getvalue().decode("utf-8-sig")
                res = import_cards_csv(raw_text)
            except (UnicodeDecodeError, ValueError) as err:
                st.error(f"Không đọc được file CSV: {err}")
            else:
                st.success(
                    f"Đã nhập {res.added} thẻ mới "
                    f"(bỏ qua {res.skipped_duplicates} thẻ trùng, {res.skipped_invalid} dòng trống)."
                )
                st.rerun()