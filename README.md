# Study Tool — Trợ lý ôn thi cá nhân

Ứng dụng desktop chạy local bằng **Streamlit + SQLite + Gemini Flash**, gom toàn bộ quy trình ôn thi vào một nơi duy nhất: đếm ngược kỳ thi, quote động lực mỗi ngày, flashcard lặp lại ngắt quãng (SM-2), sinh thẻ tự động từ slide PDF (cả chữ, sơ đồ, công thức LaTeX, trang scan) và AI gia sư hỏi bài trực tiếp theo tài liệu.

## Tính năng chính

- **Home (Dashboard):** Đếm ngược từng kỳ thi (tự đổi màu cam/đỏ khi dưới 7 ngày / dưới 24 giờ), thống kê thẻ đến hạn và gợi ý môn thi gần nhất cần ưu tiên ôn tập.
- **Học Flashcard (SM-2):** Lịch ôn thông minh với 4 mức đánh giá (`Again`, `Hard`, `Good`, `Easy`), hỗ trợ công thức LaTeX (`$...$`) và hiển thị trực tiếp hình ảnh sơ đồ từ slide.
- **Tạo thẻ từ PDF (Hybrid Rule + AI):**
  - Phân loại trang tự động bằng luật PyMuPDF (0 tốn quota): trang nhiều chữ, sơ đồ/hình ảnh, công thức toán, trang scan và trang rác (bìa/mục lục/Thank you).
  - Gom nhóm trang chữ để tiết kiệm request; render ảnh cho trang sơ đồ/công thức/scan để Gemini trích xuất LaTeX hoặc lưu ảnh làm mặt thẻ.
  - Bảng duyệt & chỉnh sửa trực tiếp trước khi lưu vào deck.
- **AI Gia sư (Hỏi bài):** Chat theo phạm vi trang PDF đã chọn, trích dẫn số trang `[Trang N]`, giới hạn lịch sử 10 tin gần nhất để tiết kiệm token và biến câu trả lời thành flashcard chỉ với 1 nút bấm.
- **Thống kê & Sao lưu:** Theo dõi chuỗi ngày học liên tiếp (Streak), biểu đồ lượt ôn 14 ngày gần nhất, Export/Import CSV giữ nguyên trạng thái SM-2 và tải bản sao lưu `study.db`.

## Cài đặt & Chạy ứng dụng

1. **Cài đặt thư viện:**
   ```bash
   pip install -r requirements.txt