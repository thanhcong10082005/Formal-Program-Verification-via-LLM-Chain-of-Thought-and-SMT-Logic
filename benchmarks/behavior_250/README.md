# Benchmark mô tả hành vi Python

MiniCPM sinh ba câu mô tả và biểu thức ứng viên cho mỗi chương trình. Cả sáu
phương pháp chấm cùng 750 câu đã cố định. Nhãn tham chiếu được lập độc lập trên
miền số nguyên từ −12 đến 12 cho mỗi tham số. Có 627 câu có nhãn TRUE hoặc FALSE
được tính điểm và 123 câu có nhãn UNKNOWN được giữ trong dữ liệu.

[Thí nghiệm với điều kiện khả đạt](reachability/README.md) giữ nguyên 750 câu và chấm trên 644 câu có nhãn xác định. Xem [so sánh SatLM với Proposed trên toàn bộ tập](reachability/satlm_250/README.md).

| Thư mục | Nội dung |
| --- | --- |
| [`inputs/`](inputs/) | Câu mô tả gốc, theo ID trong [danh sách 250 chương trình](../../dataset_250/program_ids_250.json) |
| [`reference/`](reference/) | Biểu thức và nhãn tham chiếu, hiệu chỉnh và ghi chú rà soát UNKNOWN |
| [`predictions/`](predictions/) | Verdict của Proposed, LLM judge trực tiếp, LLM judge kèm trace, ETF, ReFEree và G-Eval |
| [`metrics/`](metrics/) | Điểm tổng hợp và kết quả chấm từng câu |

`predictions/proposed.json` lưu chi tiết đối chiếu, kiểm chứng và phản ví dụ.
`predictions/comparison.json` ghép verdict của Proposed và hai LLM judge theo câu.
ETF, ReFEree và G-Eval dùng các bản điều chỉnh cho bài toán mô tả hành vi Python.

## Chấm lại kết quả đã lưu

Chạy từ thư mục gốc sau khi cài package. Bước này dùng các dự đoán đã lưu và
không gọi API.

```bash
bench=benchmarks/behavior_250
mkdir -p results
python tools/score_cot_behavior.py \
  "$bench/predictions/comparison.json" "$bench/reference/expressions.json" \
  results/behavior_250_scores.json \
  --precomputed-labels "$bench/reference/labels.json" \
  --etf "$bench/predictions/etf.json" \
  --referee "$bench/predictions/referee.json" \
  --geval "$bench/predictions/geval.json"
cmp results/behavior_250_scores.json "$bench/metrics/scores.json"
```

## Chạy một lượt mới

Đặt `TOKENLAB_BASE_URL` và `TOKENLAB_API_KEY` trong môi trường hoặc `.env`.
Dùng thư mục đầu ra mới để sinh mô tả mới.

```bash
python tools/run_cot_pilot.py \
  --program-ids dataset_250/program_ids_250.json \
  --joint-cot --loop-target-invariants --out-dir results/behavior_250_run
```

[Hai LLM judge](../../tools/run_cot_behavior_baselines.py) và
[ETF](../../tools/run_etf_cot_baseline.py) nhận `results_fixed.json` từ lượt chạy.
[ReFEree và G-Eval](../../tools/run_cot_referee.py) nhận tệp câu đã cố định.
Dùng `--help` để xem tham số và đầu vào upstream.

## Đối chiếu nghĩa bằng ba model

[Kết quả benchmark 250 chương trình](semantic_vote_250/README.md) so sánh
cổng 2/3 với MiniCPM chấm một mình trên cùng 750 câu.

Dùng ba cờ `--judge-model` với ba model ID khác nhau, ngoài MiniCPM.
MiniCPM vẫn sinh câu, dịch và dịch ngược. Mỗi model chấm độc lập cùng
cặp câu ở lượt đầu và lượt dịch lại. Cần ít nhất hai model xác nhận đủ
bốn tiêu chí để duyệt bản dịch. Phản hồi lỗi hoặc chưa chắc không tính
là phiếu đồng ý. Kết quả lưu từng phiếu theo model.

Qwen3.8-27B, DeepSeek-V4-Flash và Gemma-4-31B-IT dùng streaming với trần
4.096 token. Qwen và DeepSeek dùng `reasoning_effort=low`. Khi một lô
trả JSON thiếu hoặc sai cấu trúc, runner thử lại từng cặp.

Ba model dùng endpoint TokenLab mặc định. Để dùng endpoint tương thích
OpenAI riêng cho model thứ `N` (1–3), đặt `COT_JUDGE_N_BASE_URL` và
`COT_JUDGE_N_API_KEY` trong môi trường hoặc `.env`.

```bash
python tools/run_cot_pilot.py \
  --joint-cot --loop-target-invariants \
  --judge-model Qwen3.8-27B --judge-model DeepSeek-V4-Flash \
  --judge-model Gemma-4-31B-IT --rpm 8 \
  --out-dir results/behavior_250_majority
```
