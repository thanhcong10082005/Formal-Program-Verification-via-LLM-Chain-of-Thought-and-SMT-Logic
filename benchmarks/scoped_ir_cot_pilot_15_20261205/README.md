# Scoped IR trên 15 CoT cố định — 2026-12-05

Đã đưa đủ **15 chương trình / 72 quote** vào kết quả cuối. CoT, quote IDs và nhãn tham chiếu giữ nguyên theo hash của benchmark trước. Không sinh CoT mới, không gửi nhãn tham chiếu/dự đoán cũ vào model và không sửa IR hay nhãn bằng tay sau khi có verdict. UNKNOWN vẫn được quy FALSE khi tính metrics. Model: TokenLab `MiniCPM-V-4.7-35B-A3B`, temperature0, seed42.

## So với bản typed IR + PRE/POST trước

| Chỉ số | IR trước | Scoped IR |
| --- | ---: | ---: |
| UNKNOWN | 22 | **13** |
| TRUE gốc | 47 | **58** |
| FALSE gốc | 3 | **1** |
| Accuracy | 66,67% | **81,94%** |
| Precision TRUE | 100,00% | **100,00%** |
| Recall TRUE | 66,20% | **81,69%** |
| F1 TRUE | 79,66% | **89,92%** |
| Macro-F1 | 43,68% | **51,63%** |

UNKNOWN giảm ròng **9/22 =40,91%**. Có16 UNKNOWN cũ thành TRUE; đồng thời6 TRUE cũ và1 FALSE cũ thành UNKNOWN. Hai FALSE cũ thành TRUE; một TRUE cũ thành FALSE do lỗi dịch mới. Confusion matrix cuối:TP58,FP0,TN1,FN13.

Câu tham chiếu FALSE duy nhất, `loops/p0080 #6` (nhầm while-else với if-else), vẫn là UNKNOWN→FALSE. TN này chưa phải một refutation SMT faithful của câu CoT. Tham chiếu lệch lớp:71 TRUE/1 FALSE; luôn đoán TRUE đạt Accuracy98,61%, Macro-F1=49,65%. Không suy ưu thế tổng quát từ pilot này.

## Những gì đã implement

- `scoped_ir.py`: bundle gồm nhiều nghĩa vụ con cho một quote. Chỉ xuất một nhãn/quote; có FALSE thì FALSE, còn UNKNOWN thì UNKNOWN, tất cả TRUE mới TRUE. Số đơn vị đánh giá vẫn72.
- `CODE_TEST`/`CODE_ASSERT`: SMT kiểm `Xor(expected_predicate, actual_AST_predicate)` UNSAT trên trạng thái có kiểu. Kiểm nội dung code tests/asserts, **không** chứng minh assertion luôn pass. Wrong statement kind được bác bỏ thay vì biến thành STATE safety.
- `CONTROL`: AST xác định statement có thuộc trực tiếp body/orelse của IF được nói tới hay không; SMT kiểm quan hệ đó cùng tương đương điều kiện ENTER/SKIP. Không tự sửa controller theo code khi CoT nói sai. Quan hệ điều khiển vòng lặp nói chung chưa được hỗ trợ.
- `TRANSITION`: vùng liên tiếp trong cùng statement list gồm assignment thuần, total và whole-if thuần; không đi xuyên loop/return/assert. Snapshot ở PRE đầu vùng và predicate ở POST cuối vùng, trong cùng lượt. Compiler hạ chính xác bằng weakest precondition từ AST code thật; source không bị sửa. State/transition vẫn qua pipeline SMT/Spacer.
- Entry assumption có nghĩa vụ tồn tại trạng thái khả đạt thỏa assumption, rồi mới kiểm implication; không cho antecedent bất khả thi tạo chân lý rỗng. `pre(x)` ở PRE/assumption là alias identity của entry; ở POST/transition vẫn là snapshot riêng. Singleton variable leaves được chuẩn hóa khi tên biến có kiểu đã biết; UNREACHABLE có payload False cố định theo kind.
- Intent/scope gates chặn các lỗi rõ từ wording: mô tả check/assert thành STATE thuần, always-False mất phủ định, conditional effect thành whole-if unconditional, SKIP body nhầm orelse, CONTROL bỏ phần cập nhật giá trị, mất giới hạn negative/non-negative inputs, hoặc never-executes chỉ còn conditional SKIP. Các gate này bảo thủ, chưa phải parser NL hoàn chỉnh.
- Evidence được gắn vào substring thật của quote; chỉ cho căn chỉnh formatting backtick/whitespace/dấu câu cuối, không paraphrase hoặc thêm/bớt từ. CoT/quote gốc không đổi.
- Executor chỉ duyệt prefix tới target. Return loại chính xác đường không fall-through, không tự làm coverage của target sau nhánh return thành incomplete. Loop trước target và break/continue vẫn bảo thủ.
- Repair theo compiler/intent diagnostics và một vòng fidelity repair, rồi re-audit. Không dùng verdict chương trình, counterexample hoặc reference để sửa claim thành đúng. SMT chạy tuần tự; HTTP chạy4 worker với limiter chung.

Ví dụ sửa đúng speech act:

```text
CoT: "The critical constraint is the assertion on line 5: assert r <= 9."
Trước: STATE PRE L5: r <= 9                 → FALSE, do r=10
Sau:   CODE_ASSERT L5: predicate r <= 9     → TRUE, nội dung assert khớp
```

Ví dụ transition nhiều statement đã biểu diễn đúng:

```text
unreachable/p0003 #1: gán ba input cho a,b,c tại L2–L4
TRANSITION PRE L2 → POST L4:
    a == _initial_a AND b == _initial_b AND c == _initial_c
→ TRUE
```

## Lỗi dịch: có cải thiện nhưng chưa giải quyết triệt để

**Các lỗi dịch gây kết luận sai trong những quyết định lệch tham chiếu đã rà soát:3→1.** Đây không phải tỷ lệ fidelity trên toàn bộ CoT.

- `arithmetic/p0026 #4`: speech act STATE→CODE_ASSERT, FALSE→TRUE.
- `unreachable/p0012 #8`: STATE→CODE_TEST, FALSE→TRUE; không còn khẳng định guard luôn đúng. Query này chưa bổ sung bằng chứng riêng cho sự kiện “reaches”.
- `loops/p0080 #5`: FALSE→UNKNOWN. Snapshot cuối đoạn sai đã được thay bằng whole-if transition, nhưng model tiếp tục bỏ assumption `nd_1 !=0`; gate chặn trước verifier. Chưa dịch thành công toàn câu.
- Lỗi mới `unreachable/p0023 #3`: CoT nói nhánh else chạy khi n âm và đặt ok=1; IR lại có `CONTROL ENTER orelse when n==pre(n)`, hạ tại PRE thành **n==n**. Audit chấp nhận nhầm tautology là điều kiện n âm. SMT bác bỏ đúng việc vào else vô điều kiện, nhưng CoT gốc tham chiếu TRUE. Phần ok=1 cũng bị bỏ.

Rà soát còn xác nhận **ít nhất4 bundle nhãn TRUE bị thiếu ý**:

| Quote | Thiếu gì |
| --- | --- |
| `unreachable/p0009 #4` | Chỉ POST nhánh else ax>=0, thiếu nhánh âm và ax=abs(input). |
| `unreachable/p0018 #2` | Chỉ giữ t=a tại L5, bỏ u=b và v=t tại L6–L7. |
| `unreachable/p0012 #3` | Chỉ giữ CONTROL vào L4, bỏ giá trị c=0. |
| `unreachable/p0012 #5` | Chỉ CODE_TEST x>100, bỏ khẳng định điều kiện false trong miền xét. |

Các bundle này không bị sửa hay loại khỏi metrics sau rà soát. Nhãn đúng theo reference không bảo đảm dịch đủ. Bản cũ cũng có trường hợp thiếu ý nhưng nhãn TRUE, ví dụ `p0030 #1` chỉ giữ c=_initial_c; bản mới đã giữ cả ba phép gán. Chi tiết trong `translation_review.json`; danh sách chưa phải chứng nhận rà soát fidelity đầy đủ bằng một oracle độc lập.

## 13 UNKNOWN còn lại

Tất cả13 bị chặn trước verifier ở bước compile/intent/grounding/scope; không có UNKNOWN cuối do Z3 hoặc API.

- `conditionals/p0011 #2,#3`: region không khớp catalog.
- `conditionals/p0018 #3` và `loops/p0080 #5`: bỏ antecedent khi dùng whole-if transition.
- `conditionals/p0018 #4`: SKIP nhầm orelse; `#6`: CONTROL bỏ phần cập nhật.
- `loops/p0080 #6`, `unreachable/p0030 #3`: snapshot chưa tồn tại ở entry đã chọn.
- `unreachable/p0012 #2`: mất scope input âm; `#7`: sai phase/point; `#9`: phủ định bị mất.
- `unreachable/p0015 #3`: operator `false` không hợp lệ cho STATE.
- `unreachable/p0023 #5`: evidence không căn chỉnh nguyên văn được.

## Kiểm tra, lịch sử và tái chạy

**179 test pipeline** và **68 baseline test** đã qua trong phiên. Đối chiếu CPython độc lập trên **48.951 tổ hợp input**:0 incomplete,0 bất đồng với verdict state/transition đã kết luận. Concrete probe chụp entry thật và đọc exit thật của region, không tái sử dụng WP để kiểm transition. Kiểm tra này không xác nhận fidelity NL và không nâng UNKNOWN thành TRUE.

Trần yêu cầu là30 requests/phút. Server trả HTTP429, báo quota thực tế20/phút và có503; đã hạ limiter chung xuống18/phút. Response JSON batch nhiều ID không ổn định nên chuyển sang từng quote, giữ full CoT làm context, dùng JSON response mode. Output cap cuối2500 token, timeout60s; resume từ cache. Một lỗi serialization cuối được repair nhưng vẫn không compile được region; UNKNOWN cuối thuộc compiler, không phải API. Không có chương trình bị loại khỏi metrics.

Các snapshot `initial_serialization_failure`, `quoted_prompt_serialization_failure`, `json_mode_batch_failure`, `pre_semantic_guards`, `pre_clause_coverage` lưu các lượt chưa hoàn thiện. `checkpoints/` chứa prompts/replies và kết quả cuối. Protocol phát triển qua diagnostics trên chính pilot này; chưa phải đánh giá hold-out hay ablation từng thành phần.

```sh
python tools/run_scoped_ir_pilot.py \
  benchmarks/narrative_cot_baselines_20261205/cohort.json \
  results/scoped_ir --api-key-file amdapi.txt --rpm 30
python tools/compare_scoped_ir_pilot.py \
  results/scoped_ir/results.json results/scoped_ir/comparison.json
python tools/validate_scoped_ir_predictions.py \
  results/scoped_ir/results.json results/scoped_ir/concrete_checks.json
```

`run_config.json` ghi hash CoT/cohort/reference/code và giới hạn thực tế. Khóa API không nằm trong artifacts. Dùng output directory khác khi thay protocol; không ghi đè CoT/reference gốc.
