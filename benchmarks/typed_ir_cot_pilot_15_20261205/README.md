# Typed IR và PRE/POST trên CoT cố định — 2026-12-05

Đã chạy lại đúng **15/15 CoT** bằng TokenLab/MiniCPM-V-4.7-35B-A3B với limiter chung **30 request/phút**, gồm retry của mọi worker. Không sinh lại hoặc sửa CoT. Dùng đúng **72 đoạn trích, IDs và nhãn tham chiếu** của lượt so sánh trước; 5 ứng viên không khớp nguyên văn vẫn nằm ngoài cohort, không thay bằng đoạn mới. Model không nhận nhãn tham chiếu hoặc verdict Proposed cũ.

## Kết quả so sánh

UNKNOWN vẫn được quy về FALSE; TRUE là lớp dương. Tham chiếu không đổi:71 TRUE,1 FALSE, do agent rà soát ở lượt trước.

| Chỉ số | Bản cũ | Typed IR + PRE/POST |
| --- | ---: | ---: |
| UNKNOWN | 55 | 22 |
| TRUE gốc | 17 | 47 |
| FALSE gốc | 0 | 3 |
| Accuracy | 25.00% | 66.67% |
| Precision TRUE | 100.00% | 100.00% |
| Recall TRUE | 23.94% | 66.20% |
| F1 TRUE | 38.64% | 79.66% |
| Macro-F1 | 21.10% | 43.68% |

UNKNOWN giảm **33/55 =60%**, từ55 xuống22. Có36 UNKNOWN cũ thành kết luận (33 TRUE,3 FALSE), đồng thời3 TRUE cũ lại thành UNKNOWN; mức giảm ròng là33. Confusion matrix mới:TP=47,FP=0,TN=1,FN=24. TN duy nhất vẫn đến từ UNKNOWN→FALSE, không phải một refutation faithful đã xác nhận bằng SMT.

Kết quả là thay đổi kết hợp typed IR, native POST, snapshot PRE, catalog về biến/point và audit có timing/domain; chưa phải ablation tách riêng đóng góp từng thành phần. Mẫu lệch lớp mạnh; mốc luôn TRUE vẫn đạt Accuracy98,61%, Macro-F1=49,65%. Không thể suy ưu thế tổng quát từ mức cải thiện này.

## Phần đã implement

- `core/claim_ir.py`: IR dạng cây JSON; compiler kiểm sort integer/Boolean, arity, tên biến, availability theo phase, kích thước biểu thức và divisor nguyên dương. Các toán tử implication/Boolean/min/max được hạ thành AST xác định, rồi qua trusted backend sang Z3. Model không viết Python hay SMT-LIB trực tiếp.
- `ClaimPhase.PRE/POST` xuyên suốt suggestion, binding và kết quả; PRE giữ mặc định cũ. POST hỗ trợ assignment một biến, không phải return/assert/if/while compound. Không suy POST thành dòng L+1.
- `verification_expression`: với statement x=e, hạ C ở POST thành weakest precondition C[x←e] từ AST code thật. Reachability/nonvacuity, path guards và loop-coverage/Spacer vẫn là nghĩa vụ riêng tại statement gốc.
- IR `["pre","x"]` đọc snapshot x trước assignment trong một POST predicate; bare x là giá trị sau. Snapshot được hạ đồng thời với assignment, không bị substitute lại thành giá trị sau. Replay CPython capture giá trị trước/sau đúng từng lượt.
- Snapshot namespace dành riêng được bảo vệ khỏi biến nguồn trùng tên. POST từ chối assignment có phép chia/modulo có thể không xác định trong fragment hiện tại.
- Runner mới chỉ trích lại các quote/ID có sẵn, ghi exact source spans và kiểm hash CoT. Có một batch repair theo compiler diagnostics; không dùng counterexample/reference để sửa claim thành VERIFIED. Audit so sánh đúng phase, snapshot và domain.
- Invariant assistance dùng local deterministic fallback, không gọi Gemini. Z3 chạy tuần tự ở thread chính; chỉ HTTP/extraction chạy song song.

Ví dụ IR cho đoạn CoT nói q được tính bằng n chia nguyên11 ở L3:

```json
{"kind":"STATE","line":3,"phase":"POST",
 "predicate":["eq","q",["div",["pre","n"],11]]}
```

Với “j giảm1”, dùng POST tại assignment j, predicate `["eq","j",["sub",["pre","j"],1]]`; không dùng `j==j-1` trên hai giá trị POST.

## UNKNOWN còn lại và regression

- 9 trường hợp model đánh dấu không biểu diễn được hoặc không đủ scope trong IR hiện tại (8 có reason quá chung,1 là mô tả assignment một phần).
- 12 trường hợp không qua audit fidelity.
- 1 trường hợp POST L8 của loops/p0080.py có predicate khởi tạo đúng, nhưng executor báo coverage chưa đầy đủ. Status là UNKNOWN_TIMEOUT với reason “all modeled paths satisfy ... control-flow coverage is incomplete”; đây không phải Z3 timeout được quan sát.
- 3 quyết định TRUE cũ bị mất: unreachable/p0003 ID1 (copies ba biến), unreachable/p0009 ID4 (ax không âm) bị extractor từ chối; unreachable/p0023 ID4 (ok=1 qua cả hai nhánh) bị trích chỉ ở POST nhánh else nên audit chặn. Chi tiết có trong comparison.json.

## Ba lỗi fidelity vẫn lọt audit

Cả3 FALSE mới đều có phản ví dụ được replay đúng với **công thức** nhưng nhãn tham chiếu của **lời CoT** là TRUE. Chúng là lỗi dịch/grounding, không phải bằng chứng CoT sai:

1. `loops/p0080.py`, ID5: câu nói x+=1,y+=2 qua L12–L13, nhưng candidate POST L13 đọc pre_x của chính L13 (x đã được tăng ở L12), rồi đòi tăng x thêm1. IR cần snapshot trước cả chuỗi statement; phiên bản này chỉ hỗ trợ snapshot quanh một assignment. Audit không bắt được scope sai.
2. `unreachable/p0012.py`, ID8: câu nói code kiểm tra c<0 or c>100 bị dịch thành predicate đó luôn đúng ở PRE L9.
3. `arithmetic/p0026.py`, ID4: câu mô tả assert r<=9 bị dịch thành r<=9 luôn đúng trước assert.

Không đổi thủ công các FALSE này thành UNKNOWN/TRUE sau khi xem tham chiếu. Chúng được giữ nguyên trong metrics để phơi bày lỗi fidelity. Typed IR kiểm cú pháp/kiểu/timing không thay thế kiểm ngữ nghĩa; CODE_TEST checker và multi-statement transition scope chưa được implement trong lượt này.

## Bằng chứng kiểm thử và lịch sử

Unit/regression tests bao phủ sort/arity, variable availability, PRE/POST khác nhau, không sửa RHS theo code để làm claim đúng, assignment làm đổi tham số input, nhánh chết không vacuous, POST ở mọi lượt loop qua Spacer, replay không có tham số input, snapshot mỗi lượt và namespace collision; runner tests khóa provenance/cache và không gửi prediction/reference vào prompt.

Đối chiếu concrete trên toàn miền: **48.951 tổ hợp input**, không có budget/runtime input chưa hoàn tất và không có bất đồng với các verdict SMT đã kết luận. Phép đối chiếu này kiểm công thức và phase; không xác nhận fidelity tiếng Anh và không được dùng để nâng UNKNOWN lên TRUE.

Bản chạy đầu v1 được lưu tại initial_ir_v1_results.json: còn dùng POST mà chưa có old-value snapshots, đã làm lộ lỗi j==j-1 và một chương trình lỗi JSON. V2 thêm snapshot PRE, chạy lại extraction/audit từ cùng CoT. Hai stage JSON lỗi của v2 được tiếp tục từ cache với parser diagnostics; các phản hồi và attempts đều được lưu. Không chỉnh IR/nhãn bằng tay.

## Tệp và tái chạy

- `run_config.json`: hash CoT/cohort/reference, code hashes và cấu hình.
- `checkpoints/`: raw API responses, prompts, diagnostics, IR, audit và results.json cuối.
- `comparison.json`: metrics cũ/mới, từng ID, trường hợp khôi phục và regression.
- `concrete_checks.json`: bằng chứng thực thi predicate/PRE/POST.
- `initial_ir_v1_results.json`: giữ lịch sử bản thử đầu.

```sh
python tools/run_typed_ir_pilot.py \
  benchmarks/narrative_cot_baselines_20261205/cohort.json \
  results/typed_ir_run --api-key-file amdapi.txt --rpm 30

python tools/compare_typed_ir_pilot.py \
  results/typed_ir_run/results.json results/typed_ir_run/comparison.json

python tools/validate_typed_ir_predictions.py \
  results/typed_ir_run/results.json results/typed_ir_run/concrete_checks.json
```

Khóa API không được lưu trong artifact. Giữ output riêng nếu thay prompt/protocol; không sửa hoặc ghi đè các CoT, benchmark và nhãn tham chiếu gốc.
