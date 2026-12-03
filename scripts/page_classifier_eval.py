"""
Page Classifier Evaluation Suite (AI01 / EXP-06).
Đánh giá bộ phân loại trang (PyMuPDF heuristics) trên tập nhãn ground truth 5 class:
  - Precision, Recall, F1-score theo từng class
  - Confusion Matrix 5x5
  - Xuất báo cáo tái lập ra scripts/page_classifier_report.json

Chạy:
    python scripts/page_classifier_eval.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.page_classifier import PageType, classify_page

CLASSES: list[PageType] = ["text", "formula", "diagram", "scan", "skip"]

# Bộ 25 mẫu ground truth đa dạng tình huống thực tế (bao gồm các ca biên dễ nhầm)
# Format: (number, raw_text, clean_text, num_images, num_drawings, ground_truth_label)
GROUND_TRUTH_SAMPLES: list[tuple[int, str, str, int, int, PageType]] = [
    # --- SKIP (5 mẫu) ---
    (1, "CHƯƠNG 1: GIẢI TÍCH HÀM NHIỀU BIẾN\nI. Giới hạn\nII. Đạo hàm riêng", "CHƯƠNG 1: GIẢI TÍCH HÀM NHIỀU BIẾN\nI. Giới hạn\nII. Đạo hàm riêng", 0, 0, "skip"),
    (2, "Mục lục\n1. Khái niệm cơ bản\n2. Phân tích độ phức tạp\n3. Bài tập", "Mục lục\n1. Khái niệm cơ bản\n2. Phân tích độ phức tạp\n3. Bài tập", 0, 0, "skip"),
    (3, "Outline\n- Lecture 1: Introduction\n- Lecture 2: Search\n- Lecture 3: Planning", "Outline\n- Lecture 1: Introduction\n- Lecture 2: Search\n- Lecture 3: Planning", 0, 0, "skip"),
    (15, "Thank you for listening!\nAny questions? Q&A", "Thank you for listening!\nAny questions? Q&A", 0, 2, "skip"),
    (16, "Tài liệu tham khảo\n[1] Cormen et al., Introduction to Algorithms", "Tài liệu tham khảo\n[1] Cormen et al., Introduction to Algorithms", 0, 0, "skip"),

    # --- FORMULA (5 mẫu) ---
    (3, "Định lý Cauchy: ∀ε > 0, ∃δ > 0 sao cho ∑ a_n hội tụ và ∫ f(x)dx < ∞", "Định lý Cauchy: ∀ε > 0, ∃δ > 0 sao cho ∑ a_n hội tụ và ∫ f(x)dx < ∞", 0, 0, "formula"),
    (4, "Đạo hàm riêng và Gradient: ∇f(x, y) = (∂f/∂x, ∂f/∂y), Δu = ∂²u/∂x² + ∂²u/∂y² = 0", "Đạo hàm riêng và Gradient: ∇f(x, y) = (∂f/∂x, ∂f/∂y), Δu = ∂²u/∂x² + ∂²u/∂y² = 0", 0, 1, "formula"),
    (5, "Phân phối chuẩn: f(x) = (1 / √(2πσ²)) exp(-(x - μ)² / (2σ²)), với σ > 0", "Phân phối chuẩn: f(x) = (1 / √(2πσ²)) exp(-(x - μ)² / (2σ²)), với σ > 0", 0, 0, "formula"),
    (6, "Lỗi font ký hiệu toán: (cid:12) + (cid:15) = (cid:22) với ma trận A", "Tích phân suy rộng", 0, 0, "formula"),
    (7, "Bất đẳng thức Schwarz: |⟨u, v⟩| ≤ ‖u‖·‖v‖, ∑ x_i y_i ≤ √(∑ x_i²) √(∑ y_i²)", "Bất đẳng thức Schwarz: |⟨u, v⟩| ≤ ‖u‖·‖v‖, ∑ x_i y_i ≤ √(∑ x_i²) √(∑ y_i²)", 0, 0, "formula"),

    # --- DIAGRAM (5 mẫu) ---
    (4, "Hình 2.1: Sơ đồ kiến trúc mạng Transformer Encoder-Decoder", "Hình 2.1: Sơ đồ kiến trúc mạng Transformer Encoder-Decoder", 1, 15, "diagram"),
    (5, "Lưu đồ thuật toán tìm kiếm nhị phân trên cây AVL", "Lưu đồ thuật toán tìm kiếm nhị phân trên cây AVL", 0, 18, "diagram"),
    (6, "Biểu đồ so sánh độ trễ P50 và P95 giữa các cấu hình", "Biểu đồ so sánh độ trễ P50 và P95 giữa các cấu hình", 2, 4, "diagram"),
    (7, "Mạch logic tổ hợp gồm cổng AND, OR và Flip-Flop D", "Mạch logic tổ hợp gồm cổng AND, OR và Flip-Flop D", 1, 8, "diagram"),
    (8, "Ví dụ minh họa cây quyết định phân lớp dữ liệu", "Ví dụ minh họa cây quyết định phân lớp dữ liệu", 0, 7, "diagram"),

    # --- SCAN (5 mẫu) ---
    (2, "", "", 1, 0, "scan"),
    (3, "Trang 3", "Trang 3", 1, 0, "scan"),
    (4, "   ", "   ", 1, 0, "scan"),
    (5, "Scan_004", "Scan_004", 1, 0, "scan"),
    (6, "Ch.2", "Ch.2", 1, 0, "scan"),

    # --- TEXT (5 mẫu, bao gồm cả slide chữ có khung SmartArt nhiều nét vẽ) ---
    (6, "Thuật toán quy hoạch động giải bài toán tối ưu bằng cách chia thành các bài toán con gối nhau và lưu kết quả vào bảng nhớ để tránh tính lại nhiều lần.", "Thuật toán quy hoạch động giải bài toán tối ưu bằng cách chia thành các bài toán con gối nhau và lưu kết quả vào bảng nhớ để tránh tính lại nhiều lần.", 0, 2, "text"),
    (7, "Khái niệm cơ sở dữ liệu quan hệ: Mỗi bảng gồm các hàng (bộ) và cột (thuộc tính). Khóa chính xác định duy nhất một bản ghi, khóa ngoại đảm bảo toàn vẹn tham chiếu giữa các bảng.", "Khái niệm cơ sở dữ liệu quan hệ: Mỗi bảng gồm các hàng (bộ) và cột (thuộc tính). Khóa chính xác định duy nhất một bản ghi, khóa ngoại đảm bảo toàn vẹn tham chiếu giữa các bảng.", 0, 14, "text"),
    (8, "Ưu điểm của kiến trúc Microservices: Cho phép triển khai độc lập từng dịch vụ, dễ mở rộng theo chiều ngang và cô lập lỗi tốt hơn so với hệ thống nguyên khối truyền thống.", "Ưu điểm của kiến trúc Microservices: Cho phép triển khai độc lập từng dịch vụ, dễ mở rộng theo chiều ngang và cô lập lỗi tốt hơn so với hệ thống nguyên khối truyền thống.", 0, 0, "text"),
    (9, "Nguyên lý hoạt động của giao thức TCP: Thiết lập kết nối qua bắt tay ba bước SYN, SYN-ACK, ACK; đảm bảo truyền dữ liệu tin cậy, đúng thứ tự và kiểm soát tắc nghẽn mạng.", "Nguyên lý hoạt động của giao thức TCP: Thiết lập kết nối qua bắt tay ba bước SYN, SYN-ACK, ACK; đảm bảo truyền dữ liệu tin cậy, đúng thứ tự và kiểm soát tắc nghẽn mạng.", 0, 3, "text"),
    (10, "So sánh học có giám sát và không giám sát: Học có giám sát sử dụng dữ liệu gắn nhãn để dự đoán đầu ra, trong khi học không giám sát tìm cấu trúc ẩn hoặc cụm dữ liệu.", "So sánh học có giám sát và không giám sát: Học có giám sát sử dụng dữ liệu gắn nhãn để dự đoán đầu ra, trong khi học không giám sát tìm cấu trúc ẩn hoặc cụm dữ liệu.", 0, 1, "text"),
]


def evaluate_page_classifier() -> dict:
    matrix: dict[str, dict[str, int]] = {
        true_cls: {pred_cls: 0 for pred_cls in CLASSES} for true_cls in CLASSES
    }

    for num, raw, clean, n_img, n_draw, true_cls in GROUND_TRUTH_SAMPLES:
        pred_cls = classify_page(num, raw, clean, n_img, n_draw)
        matrix[true_cls][pred_cls] += 1

    per_class: dict[str, dict[str, float | int]] = {}
    for cls in CLASSES:
        tp = matrix[cls][cls]
        fp = sum(matrix[other][cls] for other in CLASSES if other != cls)
        fn = sum(matrix[cls][other] for other in CLASSES if other != cls)
        support = sum(matrix[cls].values())

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

        per_class[cls] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }

    total = len(GROUND_TRUTH_SAMPLES)
    correct = sum(matrix[c][c] for c in CLASSES)
    macro_f1 = sum(float(per_class[c]["f1"]) for c in CLASSES) / len(CLASSES)

    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "total_samples": total,
        "overall_accuracy": round(correct / total, 4),
        "macro_f1": round(macro_f1, 4),
        "per_class_metrics": per_class,
        "confusion_matrix": matrix,
    }


def main() -> None:
    report = evaluate_page_classifier()
    out_path = ROOT / "scripts" / "page_classifier_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== PAGE CLASSIFIER EVALUATION (AI01 / EXP-06) ===")
    print(f"Overall Accuracy: {report['overall_accuracy']:.1%} | Macro F1: {report['macro_f1']:.3f}\n")

    print("1. Per-Class Precision / Recall / F1:")
    print("| Class | Precision | Recall | F1-Score | Support |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for cls in CLASSES:
        m = report["per_class_metrics"][cls]
        print(f"| `{cls}` | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['support']} |")

    print("\n2. Confusion Matrix (Rows = Ground Truth, Cols = Predicted):")
    header = "| True \\ Pred | " + " | ".join(f"`{c}`" for c in CLASSES) + " |"
    sep = "| :--- | " + " | ".join(":---:" for _ in CLASSES) + " |"
    print(header)
    print(sep)
    for true_cls in CLASSES:
        row_vals = " | ".join(str(report["confusion_matrix"][true_cls][pred_cls]) for pred_cls in CLASSES)
        print(f"| `{true_cls}` | {row_vals} |")

    print(f"\nSaved report to: {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()