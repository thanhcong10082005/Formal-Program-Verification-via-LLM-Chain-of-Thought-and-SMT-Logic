# Pilot SatLM điều chỉnh cho Python

MiniCPM nhận mã nguồn đánh số dòng và các câu tiếng Anh đã cố định. Mỗi câu
được chuyển trực tiếp thành ràng buộc SMT-LIB2 cho các trạng thái trước dòng
đích và một vị từ cần kiểm tra. Adapter thêm cận nguyên `[-12,12]` cho các
tham số, rồi gọi Z3 để kiểm tra khả đạt và tìm trạng thái vi phạm. `UNREACHABLE`
và `COUNTEREXAMPLE` được quy về `FALSE`. Lỗi dịch hoặc solver chưa quyết định
được quy về `UNKNOWN`. Phương pháp này điều chỉnh ý tưởng của SatLM cho cùng
đầu vào benchmark. [SatLM, NeurIPS 2023](https://proceedings.neurips.cc/paper_files/paper/2023/hash/8e9c7d4a48bdac81a58f983a64aaf42b-Abstract-Conference.html)

Pilot chọn 12 chương trình để có các ca số học, rẽ nhánh, vòng lặp và dòng
không khả đạt. Có 36 câu, gồm 22 đúng, 7 sai có phản ví dụ và 7 câu ở dòng
không khả đạt. Mẫu chọn có chủ đích.

| Phương pháp | Đúng | Sai | Chưa kết luận |
| --- | ---: | ---: | ---: |
| Proposed | 35 | 0 | 1 |
| SatLM điều chỉnh | 27 | 6 | 3 |
| ReFEree | 25 | 10 | 1 |
| LLM judge trực tiếp | 24 | 12 | 0 |
| LLM judge kèm trace | 22 | 7 | 7 |
| G-Eval | 20 | 13 | 3 |
| ETF | 19 | 17 | 0 |

SatLM phân loại đúng 17/22 câu đúng, 3/7 câu sai có phản ví dụ và 7/7 câu
không khả đạt. Cả sáu lỗi có verdict xác định đều nằm trong nhóm vòng lặp.
Ở `loops/p0029.py`, câu thứ nhất yêu cầu kiểm tra `i <= j` trước mọi lần
đánh giá dòng 4. Bản dịch đưa `i <= j` vào ràng buộc trạng thái và dùng
chính nó làm vị từ. Điều này loại bỏ lần kiểm tra guard cuối cùng với
`i = 9` và `j = 6`, khiến Z3 trả kết quả đúng cho công thức được sinh nhưng
verdict sai cho câu nguồn.

Xem [dữ liệu pilot](program_ids.json), [biểu thức và verdict](predictions.json)
và [kết quả chấm](scores.json).

## Chạy mới

Từ thư mục gốc, sau khi cài package và cấu hình TokenLab:

```bash
bench=benchmarks/behavior_250
python tools/run_satlm_cot_baseline.py "$bench/inputs/sentences.json" \
  results/satlm_cot_pilot_new \
  --program-ids "$bench/reachability/satlm_pilot/program_ids.json"
```

Bỏ `--program-ids` để chạy toàn bộ tập câu. Dùng `--satlm` trong
`tools/score_cot_behavior.py` để chấm cùng các phương pháp khác trên một tập
câu có chung định danh và nội dung.
