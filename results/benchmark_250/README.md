# Kết quả benchmark 250 mẫu

Lượt chạy đầy đủ gần nhất của Proposed + MiniCPM và 14 baseline A–N trên cùng [250 chương trình](../../dataset_250/program_ids_250.json). Mỗi chương trình có một [khẳng định gốc](../../dataset_250/claim_pool.json) và một nhãn chuẩn.

| Tệp | Nội dung |
| --- | --- |
| [summary.csv](summary.csv) | Số mẫu đúng theo nhãn, tổng điểm và độ chính xác của từng phương pháp |
| [verdicts.csv](verdicts.csv) | Nhãn chuẩn và phán quyết cuối của từng phương pháp cho mỗi mẫu |
| [provenance.json](provenance.json) | Checkpoint cục bộ, commit gốc nếu có và mã SHA-256 để đối chiếu log |

Mỗi phán quyết khớp nhãn chuẩn được 1 điểm. Phán quyết khác nhãn hoặc chưa kết luận được 0 điểm. Độ chính xác bằng tổng điểm chia cho 250. Tập mẫu có 110 nhãn `VERIFIED`, 110 nhãn `COUNTEREXAMPLE` và 30 nhãn `UNREACHABLE`.

C (HoarePrompt) và H (Self-Refine) dùng mã nguồn gốc của tác giả. J, K và L chạy cục bộ. Các phương pháp dùng LLM chạy với MiniCPM-V-4.7-35B-A3B. Lượt Proposed + MiniCPM dùng bản đã sửa vị trí neo của phản hồi và có trước các sửa đổi cục bộ sau đó. CPython xác nhận cả 110 phản ví dụ của lượt này.

Các lượt đánh giá trước nằm trên [nhánh lưu trữ](https://github.com/thanhcong10082005/Formal-Program-Verification-via-LLM-Chain-of-Thought-and-SMT-Logic/tree/archive/legacy-benchmark/results).
