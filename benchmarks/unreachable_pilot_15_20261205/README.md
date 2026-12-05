# Pilot claim unreachable — 2026-12-05

Chạy thật bằng TokenLab (`https://api.tokenlab.amd.com/v1`), model
`MiniCPM-V-4.7-35B-A3B`, giới hạn chung 30 request/phút, gồm cả retry.
Code tính năng tại commit `1aa3e968`. Miền input nguyên `[-12,12]`.

Chọn có chủ đích 15 chương trình: 10 unreachable, 1 arithmetic, 2 conditionals,
2 loops. Đây không phải mẫu ngẫu nhiên để ước lượng độ chính xác toàn dataset.
Dùng joint CoT, strict translation alignment và kiểm chứng loop target.
Mỗi chương trình sinh 3 câu, không chỉnh câu hoặc biểu thức bằng tay.

14/15 chương trình hoàn tất chấm, tương ứng 42 claim. `conditionals/p0011.py`
đã sinh 3 câu nhưng phản hồi ở `strict_alternate_nli` sai định dạng JSON, kể cả
khi tiếp tục từ checkpoint để thử lại riêng stage lỗi. Ba câu này không nằm
trong bảng kết quả; checkpoint và phản hồi lỗi được giữ để kiểm tra.

| Loại claim | ĐÚNG | SAI | Chưa kết luận | Tổng |
| --- | ---: | ---: | ---: | ---: |
| STATE | 19 | 8 | 7 | 34 |
| UNREACHABLE | 8 | 0 | 0 | 8 |
| Tổng | 27 | 8 | 7 | 42 |

Verdict solver: 19 VERIFIED, 7 COUNTEREXAMPLE, 9 UNREACHABLE,
4 UNSUPPORTED; 3 câu chưa qua cổng đối chiếu bản dịch nên không tới Z3.
Trong 9 verdict UNREACHABLE có 8 claim dòng chết được chấm ĐÚNG và 1 state
claim tại dòng chết được chấm SAI.

Ví dụ từ câu thật của model:

- `unreachable/p0009.py`: “Line 8 is unreachable.” → `False @L8`,
  `kind=UNREACHABLE`, Z3 UNREACHABLE, ĐÚNG.
- `unreachable/p0012.py`: “Before every execution of line 6, x is greater than
  100.” → `x > 100 @L6`, `kind=STATE`, Z3 UNREACHABLE, SAI. Với miền input
  `[-12,12]`, nhánh `x > 100` không thể được đi vào.
- `arithmetic/p0026.py`: “Before every execution of line 5, r is less than or
  equal to 9.” → COUNTEREXAMPLE, SAI; replay xác nhận `_initial_n=10`, `r=10`.

Đối chiếu khả đạt độc lập bằng CPython tracing trên mọi tổ hợp input trong
miền: 48.926 lượt chạy cho 14 chương trình, không có input chưa chạy xong.
Cả 8 claim UNREACHABLE khớp oracle. Oracle này chỉ kiểm tra khả đạt; không phải
nhãn tham chiếu độc lập cho ý nghĩa câu tiếng Anh hoặc mọi state predicate.
Chưa có claim UNREACHABLE sai trong lượt này, nên chưa đánh giá được trường
hợp model nói dòng chết nhưng dòng thực tế có chạy.

## Tệp kết quả

- `program_ids.json`: danh sách 15 chương trình đã chọn.
- `run_config.json`: cấu hình, model và miền input.
- `checkpoints/`: câu gốc, phản hồi từng stage và `results_fixed.json`.
- `initial_failed_stage.json`: stage lỗi trước khi thử lại.
- `summary.json`: số liệu tổng hợp và kiểm tra khả đạt.
- `claims.csv`: từng câu của 14 chương trình được chấm.

## Tái chạy

Đặt `TOKENLAB_BASE_URL` và `TOKENLAB_API_KEY` trong môi trường. Khóa cục bộ
không nằm trong dữ liệu được commit. Dùng thư mục output mới để sinh lượt mới:

```sh
python tools/run_cot_pilot.py \
  --program-ids benchmarks/unreachable_pilot_15_20261205/program_ids.json \
  --joint-cot --loop-target-invariants --rpm 30 \
  --out-dir results/unreachable_pilot_new

python tools/summarize_unreachable_pilot.py \
  results/unreachable_pilot_new/results_fixed.json \
  --out-dir results/unreachable_pilot_new
```

Với checkpoint hiện tại, chạy lại cùng `--out-dir` để tiếp tục stage lỗi;
các stage thành công và các câu CoT đã cố định được giữ nguyên.
