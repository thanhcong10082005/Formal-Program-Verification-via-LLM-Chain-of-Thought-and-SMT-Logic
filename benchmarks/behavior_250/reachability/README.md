# Benchmark với điều kiện khả đạt

Thí nghiệm dùng nguyên 750 câu của benchmark mô tả hành vi và cùng mô hình MiniCPM.
Một câu nhận `TRUE` khi dòng được ghé ít nhất một lần và vị từ đúng tại mọi lần
ghé trong miền số nguyên `[-12, 12]`. `FALSE` gồm hai lý do riêng:
`COUNTEREXAMPLE` khi có một lần ghé vi phạm, và `UNREACHABLE` khi dòng được xác
định là không khả đạt. Bộ tham chiếu gán lý do `UNREACHABLE` khi có vị từ tham
chiếu hợp lệ, đã xét hết miền và không ghé dòng đích. Các trường hợp chưa đủ
bằng chứng giữ `UNKNOWN`.

Cả năm đối chứng được gọi lại với cùng quy ước khả đạt. ETF giữ cơ chế ánh xạ
thực thể. ReFEree đưa tiêu chí khả đạt vào hạng mục chức năng. G-Eval đưa điều
kiện vào hướng dẫn cho thang 1–5. Hai LLM judge dùng cùng prompt, với tùy chọn
có hoặc không có vết thực thi. Đầu ra Proposed dùng lại các phán quyết nội bộ
đã lưu và ánh xạ `UNREACHABLE` sang `FALSE`. ETF và hai LLM judge dùng
batch tối đa 8 chương trình, so với 1 và 2 ở lượt cũ. Các chênh lệch thực nghiệm
phản ánh cả quy ước prompt và thay đổi kích thước batch.

[Nhãn tham chiếu](reference_labels.json) gồm 455 `TRUE`, 189 `FALSE` và
106 `UNKNOWN`. Có đúng 17 câu đổi từ `UNKNOWN` sang `FALSE`, tất cả có lý do
`UNREACHABLE`. Mã băm 750 câu và vị từ tham chiếu khớp benchmark gốc.

## Kết quả

[SatLM điều chỉnh trên toàn bộ 750 câu](satlm_250/README.md).

Tất cả phương pháp có 750 dự đoán. Điểm chính của thí nghiệm này tính trên
644 câu có nhãn xác định. Cột 627 giữ cùng tập câu cho hai lượt chạy.

| Phương pháp | Đúng cũ / 627 | Đúng mới / 627 | Đúng / 644 | Sai / 644 | Chưa kết luận / 644 | Bác bỏ / 17 câu không khả đạt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Proposed | 577 | 577 | 594 | 6 | 44 | 17 |
| LLM judge trực tiếp | 465 | 462 | 469 | 172 | 3 | 7 |
| LLM judge kèm trace | 487 | 479 | 482 | 145 | 17 | 3 |
| ETF | 308 | 417 | 422 | 186 | 36 | 5 |
| ReFEree | 426 | 444 | 448 | 175 | 21 | 4 |
| G-Eval | 441 | 396 | 397 | 169 | 78 | 1 |

Xem [đối chiếu hai lượt](comparison.json), [điểm chi tiết](scores.json) và
[dự đoán](predictions/). Có thể chấm lại từ dữ liệu đã lưu mà không gọi API.

```bash
bench=benchmarks/behavior_250
exp="$bench/reachability"
mkdir -p results
python tools/score_cot_behavior.py "$exp/predictions/judges.json" \
  "$bench/reference/expressions.json" results/reachability_scores.json \
  --precomputed-labels "$exp/reference_labels.json" \
  --etf "$exp/predictions/etf.json" --referee "$exp/predictions/referee.json" \
  --geval "$exp/predictions/geval.json"
cmp results/reachability_scores.json "$exp/scores.json"
```

## Chạy mới

Chạy từ thư mục gốc, với package đã cài và cấu hình TokenLab đặt trong môi
trường hoặc `.env`. ETF dùng bản checkout upstream có revision được ghim trong
adapter. ReFEree và G-Eval dùng cùng tệp `model.zip` của bản phát hành upstream.

```bash
bench=benchmarks/behavior_250
run=results/reachability_250
mkdir -p "$run/reference"
python tools/label_cot_reference.py "$bench/inputs/sentences.json" "$run/reference" \
  --overrides "$bench/reference/overrides.json" --input-limit 390625
python tools/run_cot_behavior_baselines.py "$bench/predictions/proposed.json" "$run/judges" --batch-size 8
python tools/run_etf_cot_baseline.py "$bench/predictions/proposed.json" "$run/etf" \
  --etf-upstream "$ETF_CHECKOUT" --batch-size 8
python tools/run_cot_referee.py "$bench/inputs/sentences.json" "$run/referee" \
  --upstream "$REFEREE_ZIP" --method referee --batch-size 16 --json-mode
python tools/run_cot_referee.py "$bench/inputs/sentences.json" "$run/geval" \
  --upstream "$REFEREE_ZIP" --method geval --batch-size 20 --json-mode
python tools/score_cot_behavior.py "$run/judges/behavior_comparison.json" \
  "$run/reference/reference.json" "$run/scores.json" \
  --precomputed-labels "$run/reference/reference_labels.json" \
  --etf "$run/etf/comparison.json" --referee "$run/referee/comparison.json" \
  --geval "$run/geval/comparison.json"
```
