
from ai.chat import build_system_prompt
from ai.llm import parse_cards
from ai.page_classifier import PageInfo, classify_page
from ai.rag import retrieve_tutor_context
from scripts.retrieval_ablation import run_ablation


def test_page_classifier_ground_truth_accuracy():
    """AI01: Kiểm tra độ chính xác của bộ phân loại trang không tốn token."""
    cases = [
        # (number, raw_text, clean_text, num_images, num_drawings, expected_type)
        (1, "CHƯƠNG 1: GIẢI TÍCH\nI. Giới hạn\nII. Đạo hàm", "CHƯƠNG 1: GIẢI TÍCH\nI. Giới hạn\nII. Đạo hàm", 0, 0, "skip"),
        (2, "Mục lục\n1. Khái niệm\n2. Ứng dụng", "Mục lục\n1. Khái niệm\n2. Ứng dụng", 0, 0, "skip"),
        (3, "Định lý Cauchy: ∀ε > 0, ∃δ > 0 sao cho ∑ a_n hội tụ và ∫ f(x)dx < ∞", "Định lý Cauchy: ∀ε > 0, ∃δ > 0 sao cho ∑ a_n hội tụ và ∫ f(x)dx < ∞", 0, 0, "formula"),
        (4, "Hình 2.1: Sơ đồ kiến trúc mạng Transformer", "Hình 2.1: Sơ đồ kiến trúc mạng Transformer", 1, 15, "diagram"),
        (5, "", "", 1, 0, "scan"),
        (6, "Thuật toán quy hoạch động giải bài toán tối ưu bằng cách chia thành các bài toán con gối nhau và lưu kết quả vào bảng nhớ để tránh tính lại nhiều lần.", "Thuật toán quy hoạch động giải bài toán tối ưu bằng cách chia thành các bài toán con gối nhau và lưu kết quả vào bảng nhớ để tránh tính lại nhiều lần.", 0, 2, "text"),
    ]

    correct = 0
    for num, raw, clean, n_img, n_draw, expected in cases:
        pred = classify_page(num, raw, clean, n_img, n_draw)
        if pred == expected:
            correct += 1

    accuracy = correct / len(cases)
    assert accuracy == 1.0


def test_flashcard_extraction_validation_and_dedup():
    """AI05 & AI07: Validate cấu trúc thẻ, lọc thẻ thiếu trường, chống trùng lặp và chuẩn hóa bảng."""
    raw_llm_json = """```json
    {
      "flashcards": [
        {"front": "Định nghĩa BFS?", "back": "Duyệt theo chiều rộng dùng hàng đợi (tr. 1)", "needs_image": false},
        {"front": "định nghĩa bfs?", "back": "Bản trùng lặp cần bị loại bỏ (tr. 1)", "needs_image": false},
        {"front": "", "back": "Thẻ lỗi thiếu câu hỏi", "needs_image": false},
        {"front": "So sánh BFS và DFS", "back": "| Tiêu chí | BFS | DFS | | :--- | :---: | :---: | | Cấu trúc | Queue | Stack | (tr. 2)", "needs_image": true}
      ]
    }
    ```"""
    cards = parse_cards(raw_llm_json)
    assert len(cards) == 2
    assert cards[0]["front"] == "Định nghĩa BFS?"
    assert cards[1]["needs_image"] is True
    assert "| :--- | :---: | :---: |\n| Cấu trúc | Queue | Stack |" in cards[1]["back"]


def test_rag_retrieval_returns_accurate_page_citations_and_out_of_scope_guard():
    """RG08, TC-11, TC-12: Kiểm tra trích dẫn trang chính xác và system prompt chặn bịa kiến thức ngoài tài liệu."""
    long_pages = [
        PageInfo(
            number=i,
            raw_text="",
            text=f"Trang {i}: Nội dung chuyên đề số {i} về kiến trúc hệ thống phân tán và cơ sở dữ liệu quan hệ. " * 25,
            char_count=2200,
            num_images=0,
            num_drawings=0,
            page_type="text",
            selected=True,
        )
        for i in range(1, 10)
    ]
    # Chèn từ khóa đặc thù ở trang 7
    long_pages[6].text += "\nThuật toán đồng thuận Raft bầu chọn Leader thông qua nhiệm kỳ Term và Log Replication."

    ctx, cited_pages = retrieve_tutor_context(
        "test-rag-citations",
        long_pages,
        "Thuật toán đồng thuận Raft bầu chọn Leader như thế nào?",
        top_k=3,
    )
    assert 7 in cited_pages
    assert "[Trang 7]" in ctx

    sys_prompt = build_system_prompt(ctx)
    assert "[Trang N]" in sys_prompt
    assert "ngoài phạm vi tài liệu" in sys_prompt.lower() or "không đề cập" in sys_prompt.lower()


def test_rag_ablation_suite_metrics_and_rrf_performance():
    """RG01, RG10, X04: Đảm bảo Hybrid RRF đạt chất lượng truy xuất cao trên tập đánh giá chuẩn."""
    report = run_ablation(k=3)
    rrf = report["results"]["E3_Hybrid_RRF"]
    assert rrf["Recall@3"] >= 0.90
    assert rrf["MRR@3"] >= 0.90
    assert rrf["nDCG@3"] >= 0.90