# Benchmark cổng đối chiếu nghĩa

So sánh MiniCPM làm judge đơn với Qwen3.8-27B, DeepSeek-V4-Flash và Gemma-4-31B-IT bỏ phiếu 2/3 ở commit `cc58f7f`.
Hai cấu hình dùng chung 750 câu trên 250 chương trình và cùng bản dịch ban đầu.
Khi bản dịch không qua cổng, runner dùng lại bản dịch đã lưu nếu yêu cầu trùng khớp hoặc gọi MiniCPM với yêu cầu mới.
Nhãn tham chiếu CPython dùng miền số nguyên từ −12 đến 12. Có 644 câu có nhãn xác định và 106 câu không tính điểm. Điểm đo phán quyết cuối của pipeline về câu mô tả hành vi. Các cặp câu dịch ngược trong bộ này chưa có nhãn độ khớp độc lập.

| Tập chấm | Cổng | Đúng | Sai | Chưa kết luận |
| --- | --- | ---: | ---: | ---: |
| 644 câu | MiniCPM | 594/644 | 6 | 44 |
| 644 câu | 2/3 | 591/644 | 1 | 52 |
| 627 câu gốc | MiniCPM | 577/627 | 6 | 44 |
| 627 câu gốc | 2/3 | 574/627 | 1 | 52 |
| 17 câu không khả đạt | MiniCPM | 17/17 | 0 | 0 |
| 17 câu không khả đạt | 2/3 | 17/17 | 0 | 0 |

Lượt thử lại xử lý 16 chương trình có lỗi phản hồi API mà phiếu thiếu có thể làm đổi quyết định 2/3.

Lượt đầu 2/3 có 589/644 câu đúng, 0 câu sai và 55 câu chưa kết luận.

| Cổng | Tỷ lệ có kết luận | Đúng trong số đã kết luận | Báo đúng nhầm | Bác bỏ nhầm |
| --- | ---: | ---: | ---: | ---: |
| MiniCPM | 600/644 (93.2%) | 594/600 (99.0%) | 0 | 6 |
| 2/3 | 592/644 (91.9%) | 591/592 (99.8%) | 0 | 1 |

Trên 644 câu, có 5 câu chỉ 2/3 chấm đúng và 8 câu chỉ MiniCPM chấm đúng.

Xem [kết quả từng câu và phiếu từng model](report.json), [câu mô tả cố định](../inputs/sentences.json) và [nhãn tham chiếu](../reachability/reference_labels.json).
