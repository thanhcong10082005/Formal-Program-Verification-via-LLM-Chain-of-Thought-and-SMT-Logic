# Roundtrip trên 5 CoT cũ

Đã hoàn tất 15/15 kết quả. CoT và nhãn không đổi. Đơn vị chấm là nguyên CoT; UNKNOWN→FALSE, TRUE là lớp dương. Đây là pilot phát triển có sửa lỗi tích hợp, không phải holdout hoặc bằng chứng về chất lượng tổng quát của paper.

## Protocol

- Chọn 5 ID đầu theo thứ tự từ 15 CoT cũ trước khi gọi model: 2 TRUE/3 FALSE. Nguồn và nhãn được copy nguyên từ corpus đã khóa; `conditionals/p0011` có nhãn nhạy với cách đọc câu chữ, vẫn giữ nguyên.
- TokenLab MiniCPM-V-4.7-35B-A3B, temperature0, seed42, max3000 output tokens/call. Trần yêu cầu30rpm; limiter chung15rpm gồm HTTP retries vì server từng báo quota20. Có lỗi429 do key đủ4 requests đồng thời khi một benchmark khác cũng hoạt động.
- Roundtrip là adaptation mới: scoped Boolean SMT terms→trusted obligation compiler, giữ AST/executor/backend. Không để LLM tạo constraints mô phỏng code. Có metadata kind/point/PRE–POST/region/control. Không có giới hạn12 nghĩa vụ. Kiểm F1/F2 cùng scope và signature, không dùng code invariants để che chênh lệch nghĩa.
- Lượt nền T1→T2→T3; tối đa3 semantic repairs, tái tạo downstream sau khi sửa. Tối đa3 syntax repairs/stage ở bản v2. NLI không tham gia gate. Một phần CoT không formalize đủ→UNKNOWN. Roundtrip pass không phải nhãn TRUE; verdict cuối vẫn từ code verifier.
- Bản đầu được khóa ở commit556e200b, nhưng adapter nhầm missing coverage_complete với declared unsupported. Bản v2 sửa validation và cho3 syntax repairs. Giữ nguyên prompt T1 ban đầu; tái dùng 4 phản hồi T1 thành công của bản đầu, không sinh lại các draw đó. Arithmetic T1 chưa có phản hồi vì429 nên được gọi lại. Proposed/A giữ nguyên 10 kết quả đã chạy, với source hashes trong seed_provenance.json. Bản đầu và mọi raw response được giữ. Không chọn kết quả theo verdict thuận lợi.

## Metrics

| Method | F1 TRUE | Macro-F1 | Accuracy | UNKNOWN | TP/FP/TN/FN |
|---|---:|---:|---:|---:|---|
| roundtrip | 0.00% | 37.50% | 60.00% | 5/5 | 0/0/3/2 |
| proposed_scoped_ir | 0.00% | 28.57% | 40.00% | 4/5 | 0/1/2/2 |
| baseline_a | 80.00% | 80.00% | 80.00% | 2/5 | 2/1/2/0 |

Luôn đoán FALSE đạt accuracy60% và F1 TRUE0 trên tập này. Roundtrip đạt cùng mốc đó vì cả5 đềuUNKNOWN, không phải đã bác bỏ được3 CoT sai. Không có UNKNOWN nào của Roundtrip do Z3 timeout.

| Program | Ref | Roundtrip | Proposed | A |
|---|---|---|---|---|
| arithmetic/p0026.py | FALSE | UNKNOWN | UNKNOWN | UNKNOWN |
| conditionals/p0011.py | FALSE | UNKNOWN | TRUE | UNKNOWN |
| conditionals/p0018.py | TRUE | UNKNOWN | UNKNOWN | TRUE |
| loops/p0029.py | TRUE | UNKNOWN | UNKNOWN | TRUE |
| loops/p0080.py | FALSE | UNKNOWN | UNKNOWN | TRUE |

## Lỗi dịch và giới hạn kết luận

| Method | UNKNOWN trước verifier | Lỗi sai nghĩa xác nhận / số được nhận vào verifier |
|---|---:|---|
| roundtrip | 5 | N/A (0 accepted) |
| proposed_scoped_ir | 4 | 1/1 |
| baseline_a | 2 | 1/3 |

Các số lỗi ngữ nghĩa là cận dưới từ assistant review, không phải chứng nhận rằng các bản còn lại faithful. `translation_audit.json` giữ review từng kết quả; `fidelity_witnesses.json` chứa chứng cứ chạy thực tế.

- **Roundtrip:** cả5 dừng ở T1: arithmetic/p0026, conditionals/p0018, loops/p0029 còn sai SMT prefix/schema sau bounded repair; conditionals/p0011 và loops/p0080 chuyển sang explicit unsupported. Không có T2/T3 hoặc phép kiểm tương đương trên dữ liệu model thực tế. Vì vậy pilot này đánh giá thất bại của front-end adaptation/prompt/interface trên model hiện tại, chưa đo được giá trị semantic roundtrip repair. Không thể kết luận paper Roundtrip nói chung kém hơn.
- **Proposed:** arithmetic/p0026 lỗi evidence; conditionals/p0018 vượt12 nghĩa vụ; loops/p0029 StopIteration grounding; loops/p0080 response truncated. conditionals/p0011 được audit chấp nhận nhưng thiếu conditional update res=1/res=0: range res∈{0,1} không tương đương ý CoT. Đây là1 accepted omission; nhãn whole-CoT gốc vẫnFALSE như protocol.
- **Baseline A:** arithmetic/p0026 và conditionals/p0011 trả claim:null, thànhUNKNOWN. loops/p0080 được VERIFIED nhưng encoding sai while-else: input n0,nd0 bị mô hình thành x0,y0; code thật có x2,y1 và AssertionError. Đây là1 false positive do mô phỏng sai chương trình. Hai TRUE còn lại không được chứng nhận bao phủ từng factual clause chỉ nhờ verdict đúng.

Kết luận: Roundtrip adaptation hiện chưa cải thiện F1/UNKNOWN vì formalizer chưa tạo được đầu vào hợp lệ để bắt đầu roundtrip. BaselineA có F1 cao nhất trong5 mẫu nhưng vẫn có lỗi dịch sai lọt solver. Việc cần xác minh tiếp là formalizer/interface, không phải tăng timeout Z3. Nếu thay prompt/model phải tạo protocol mới và báo đây là phát triển tiếp, không gọi là kết quả holdout.

## Calls và kiểm tra

| Method | Recorded calls (kể cả cache reuse) | Output tokens |
|---|---:|---:|
| roundtrip | 16 | 14715 |
| proposed_scoped_ir | 11 | 6948 |
| baseline_a | 8 | 1736 |

Calls chưa tính riêng từng HTTP attempt trong retry; chi phí phát triển v1 được ghi riêng trong resource_usage.json. Các phương pháp không có cùng số calls, nên không phải equal-budget ablation.

50 test liên quan pass, gồm test offline T1→T2→T3 pass rồi code verifier trả FALSE cho claim r<=9 tại arithmetic/p0026. Test dùng fixtures, không được coi là Roundtrip model đã chạy qua cả ba tầng. CoT/reference/source hashes được kiểm lại. Không chạy lại benchmark250.

Tái lập/resume đúng bản v2: `.venv/bin/python tools/run_roundtrip_cot5.py`; checkpoint thành công và kết quả đã lưu được tái dùng. Mã v2 ở commitad7c36a6; không chạy bản v1 với runner v2. Artifacts chính: protocol.json, cohort.json, reference.json, seed_provenance.json, predictions.json, metrics.json, translation_audit.json, fidelity_witnesses.json, resource_usage.json và methods/. Không có khóa API trong artifacts.
