# SatLM điều chỉnh trên 750 câu

SatLM chạy mới trên cả 250 chương trình và 750 câu cố định. So sánh với
phán quyết Proposed đã lưu theo cùng quy ước khả đạt, trên 644 câu có nhãn
xác định. Còn 106 nhãn tham chiếu `UNKNOWN`.

| Phương pháp | Đúng | Sai | Chưa kết luận | Đúng / 644 |
| --- | ---: | ---: | ---: | ---: |
| Proposed | 594 | 6 | 44 | 92,2% |
| SatLM điều chỉnh | 397 | 184 | 63 | 61,6% |

Trên 172 câu có phản ví dụ tham chiếu, Proposed bác bỏ 165 câu và SatLM bác
bỏ 50 câu. Trong 50 phán quyết `FALSE` của SatLM, Z3 tìm được vi phạm trong
bản mã hóa ở 34 câu. 16 câu còn lại bị gán `UNREACHABLE` dù tham chiếu đã
tìm được lần ghé vi phạm. Trên 17 câu không khả đạt, Proposed bác bỏ 17 câu
và SatLM bác bỏ 12 câu.

Chênh lệch lớn nhất nằm ở nhóm vòng lặp. Proposed chấm đúng 350/385 câu và
SatLM chấm đúng 179/385. Có 27 câu SatLM chấm đúng mà Proposed chấm sai hoặc
chưa kết luận.

Lượt đầu gặp lỗi tiến trình Z3 khi chạy nhiều luồng. Adapter hiện dùng
context riêng cho mỗi phép kiểm. Lượt chạy tiếp tục từ checkpoint, và khi
kiểm lại ngoại tuyến cả 750 bản dịch, toàn bộ trạng thái solver đều khớp.

- [Đối chiếu tổng hợp](comparison.json)
- [Biểu thức SMT-LIB2 và phán quyết của SatLM](predictions.json)
- [Kết quả chấm từng câu](scores.json)

## Chạy lại

Từ thư mục gốc, sau khi cài package và cấu hình TokenLab:

```bash
bench=benchmarks/behavior_250
python tools/run_satlm_cot_baseline.py "$bench/inputs/sentences.json" \
  results/satlm_cot_250_new --workers 4 --rpm 24
```

Để chấm ngoại tuyến, dùng lệnh chấm trong [benchmark khả đạt](../README.md)
và thêm `--satlm "$bench/reachability/satlm_250/predictions.json"`.
