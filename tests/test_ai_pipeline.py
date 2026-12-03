
from ai.chat import build_system_prompt
from ai.llm import parse_cards
from ai.page_classifier import PageInfo
from ai.rag import retrieve_tutor_context
from scripts.page_classifier_eval import CLASSES, evaluate_page_classifier
from scripts.retrieval_ablation import run_ablation


def test_page_classifier_per_class_metrics_and_confusion_matrix():
    """AI01: Đánh giá Precision, Recall, F1 theo từng class và Confusion Matrix trên tập ground truth."""
    report = evaluate_page_classifier()
    assert report["total_samples"] >= 25
    assert report["macro_f1"] >= 0.95

    for cls in CLASSES:
        metrics = report["per_class_metrics"][cls]
        assert metrics["precision"] >= 0.80
        assert metrics["recall"] >= 0.80
        assert metrics["f1"] >= 0.85

    matrix = report["confusion_matrix"]
    total_in_matrix = sum(sum(row.values()) for row in matrix.values())
    assert total_in_matrix == report["total_samples"]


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