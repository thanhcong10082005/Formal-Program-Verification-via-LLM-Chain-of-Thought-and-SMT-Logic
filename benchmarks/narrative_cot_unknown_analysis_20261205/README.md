# Phân tích 55 UNKNOWN của Proposed — 2026-12-05

Phạm vi là đúng 55 UNKNOWN trên 72 đoạn trích có provenance của
`narrative_cot_baselines_20261205`, không gồm 5 ứng viên không khớp nguyên văn
CoT đã bị loại chung khỏi phép so sánh. Không sửa CoT, ứng viên trích xuất gốc,
nhãn tham chiếu, dự đoán hoặc metrics đã công bố. Phân tích và thử nghiệm đều
offline; không gọi LLM mới.

## Vì sao Accuracy thấp

Trong tập tham chiếu có 71 TRUE, 1 FALSE. Proposed chấp nhận đúng 17 TRUE;
55 trường hợp còn lại UNKNOWN bị đổi thành FALSE theo quy tắc đã chọn.
Trong đó 54 trở thành FN và 1 trở thành TN. Confusion matrix là
TP=17, FP=0, TN=1, FN=54; Accuracy=18/72=25%, Recall TRUE=17/71=23,94%.
TN đó đến từ abstention được đổi nhãn, không phải một refutation của solver.

**Không có UNKNOWN nào trong 55 trường hợp do Z3 timeout hoặc trả unknown.**
54 trường hợp bị chặn trước khi gọi pipeline, 1 trường hợp bị Anchor Gate từ
chối trước SMT vì biến chưa được khởi tạo. Không nên suy từ các kết quả này
rằng tăng timeout hoặc loop unrolling sẽ giải quyết nhóm UNKNOWN đang xét.

## Phân loại theo bước bị chặn

| Bước | Số lượng | Ý nghĩa |
| --- | ---: | --- |
| Audit ngữ nghĩa từ chối/không chắc | 34 | Sai timing, sai loại mệnh đề, thiếu trạng thái trước/sau; cũng có audit bác bỏ sai |
| Cú pháp Python không hợp lệ | 15 | 12 biểu thức dùng `implies`, 3 biểu thức dùng `=>` cho control flow/transition |
| Nhầm guard sai thành dòng chết hoặc wording mơ hồ | 3 | Hai trường hợp sai kind; một câu “never be triggered” bị chặn thận trọng |
| Dịch guard luôn sai thành hằng `False` | 1 | Mất đối tượng guard cần phủ định |
| Anchor Gate | 1 | `s1` chưa được gán trước dòng đầu tiên gán nó |
| Toán tử ngoài subset | 1 | `(ok == 0) is False` |
| Z3 unknown/timeout | **0** | Không có trường hợp nào đã tới solver |

34 trường hợp audit gồm:

- 20 mô tả kết quả sau phép gán bị gắn thành pre-state trước phép gán.
- 7 mô tả “code kiểm tra/assert g” bị đổi thành “g luôn đúng”, hoặc thành
  một state tautology không giữ ý nghĩa hành vi.
- 3 quan hệ chuyển trạng thái cần giá trị cũ/mới (`old_i`, `old_j`).
- 1 mô tả khởi tạo bị nâng thành bất biến ở mọi lần kiểm tra loop header.
- 2 audit bỏ quên miền input cố định `[-12,12]`.
- 1 audit bác bỏ ánh xạ phù hợp và có cờ Boolean mâu thuẫn với lý do giải thích.

Tính cả Anchor Gate, có **21/55** trường hợp có nguyên nhân chính là nhầm
thời điểm sau phép gán thành trước phép gán. Các nhóm là nhãn nguyên nhân
chính, không phủ nhận một ứng viên có thể còn lỗi khác. Ví dụ sửa cú pháp
`implies` chưa tự động sửa được anchor hoặc scope của chính ứng viên đó.

## Ví dụ và thử nghiệm Z3 thật

### 1. Kết quả phép gán bị kiểm tra quá sớm

CoT của `arithmetic/p0026.py` nói:

> on line 3, where `q` is calculated as the integer division of `n` by 11

Extractor gắn `q == n // 11 @PRE L3`. Trước L3, `q` chưa được gán nên audit
từ chối đúng. Trên basic block thẳng này, kiểm tra cùng quan hệ ở `PRE L4`
giữ thời điểm sau phép tính: **Z3 VERIFIED**.

Tương tự, `unreachable/p0018.py` nói L4 tính `s1 = a + b`. Ứng viên cũ
`s1 == a+b @PRE L4` qua nhầm audit nhưng bị Anchor Gate chặn. Bản rà soát
`s1 == a+b @PRE L5` được **VERIFIED**.

Đây là lỗi định vị của extractor. Không được áp dụng quy tắc máy móc `L+1`
cho mọi câu: dòng tiếp theo có thể là `else`, điểm hợp nhánh hoặc loop header.

### 2. Cú pháp không phải Python

`unreachable/p0012.py`, ID2 có ứng viên:

```text
(-12 <= _initial_x <= -1) implies (x < 0)
```

Parser Python từ chối trước SMT. Mã hóa Boolean tương đương:

```python
(not (-12 <= _initial_x <= -1)) or (x < 0)
```

giữ nguyên anchor L3 và được **VERIFIED**. Không được biến mọi `=>` thành
implication một cách mù quáng: `(n < 0) => return` là mô tả control flow,
không phải một Boolean state predicate hợp lệ.

### 3. Guard sai không có nghĩa dòng guard chết

`unreachable/p0007.py`, ID3 nói điều kiện `r >= 5` ở L4 không thể đúng.
Extractor tạo `UNREACHABLE: False @L4`, mặc dù L4 được chạy để kiểm tra guard.
Cổng bằng chứng chặn nó đúng. Bản tương ứng ý CoT là
`STATE: not (r >= 5) @L4`, được **VERIFIED**.

`unreachable/p0001.py`, ID2 nói “this boolean expression will always evaluate
to False”, nhưng extractor xuất hằng `False @L3`. Bản rà soát là
`not (a > 10 and a < 5) @L3`, được **VERIFIED**. CoT không bị thay đổi.

### 4. Audit bác bỏ vì quên miền input

`unreachable/p0012.py`, ID7 nói sau nhánh, `0 <= c <= 12`. Extractor đã gắn
đúng `0 <= c <= 12 @L9`; audit lại cho rằng mệnh đề chuẩn hóa không giới hạn
input, trong khi toàn bài toán và precondition SMT đều là `[-12,12]`.
Giữ nguyên biểu thức và anchor, truyền đúng miền đã công bố: **VERIFIED**.
ID9 `not (c < 0 or c > 100) @L9` có cùng lỗi audit và cũng **VERIFIED**.

Đây là chỗ cần sửa context/phạm vi của audit, không phải tăng timeout Z3.

### 5. Hạn chế translator nằm sau một lỗi audit khác

`unreachable/p0030.py`, ID3 nói sau chuỗi nhánh, `m` là giá trị lớn nhất.
`m == max(a,b,c) @L10` là biểu diễn phù hợp; audit cho cờ từ chối dù phần lý
do cuối cùng cũng nhận ra ánh xạ này hợp lệ. Khi thử bỏ qua audit để chẩn
đoán, translator hiện tại trả **TRANSLATION_ERROR: max requires 2 args**.

Hạ biểu thức integer tương đương về `m == max(a, max(b,c)) @L10` được
**VERIFIED**. Đây là giới hạn chuẩn hóa/SMT lowering, không phải Z3 unknown.
Lỗi này chưa xuất hiện ở verdict gốc vì audit đã chặn trước đó.

### 6. Không được làm mất điều kiện khi dời anchor

`unreachable/p0009.py`, ID2 nói **nếu x âm**, L4 đặt `ax=-x`.
Ở điểm hợp nhánh L7, bản giữ scope là:

```python
(not (x < 0)) or (ax == -x)
```

Bản đó được **VERIFIED**. Nếu bỏ điều kiện và kiểm tra `ax == -x @L7`, Z3
trả **COUNTEREXAMPLE**, replay xác nhận với `x=1, ax=1`.

Đối chứng khác: đưa `b > m @L6` của `conditionals/p0018.py` thẳng tới solver
sẽ có phản ví dụ. CoT chỉ nói code *kiểm tra* `b > m`, nên phản ví dụ đó không
chứng minh CoT sai; nó cho thấy ứng viên STATE sai nghĩa.

## Cách giảm UNKNOWN mà giữ nguyên CoT

Ưu tiên các thay đổi ở tầng biểu diễn và kiểm tra, không sửa lời CoT:

1. **Trích xuất có kiểu và timing.** Có `phase=PRE/POST`, `visit=FIRST/ALL`,
   guard/branch scope, và vị trí từ CFG. Với câu về kết quả phép gán, dùng
   post-state thật hoặc ánh xạ tới pre-state tương đương đã kiểm tra CFG.
   Giữ antecedent ở trạng thái cũ nếu chính phép gán sửa biến của guard.
2. **Sinh Boolean AST hoặc schema toán tử, không sinh công thức tự do.**
   Chuẩn hóa implication thành `not A or B`; `(BooleanExpr is False)` thành
   `not BooleanExpr`; multi-argument min/max thành các call hai đối số.
   Không áp dụng quy tắc identity cho đối tượng Python tùy ý, và không cố
   ép `return`/old-value transition vào một state expression.
3. **Audit có context đầy đủ và chẩn đoán nhất quán.** Đưa input domain,
   phase, visit scope và proposition thực sự gửi tới solver vào audit. Kiểm
   tra các cờ/mã lý do không tự mâu thuẫn. Với trường hợp không nhất quán,
   yêu cầu audit lại từ bằng chứng, không tự lấy câu “valid” trong reason để
   ghi đè cờ False, và không dùng VERIFIED làm bằng chứng dịch đúng nghĩa.
4. **Có checker phù hợp cho mệnh đề ngoài STATE.** Bảy câu mô tả test/assert
   có thể đi qua AST/CFG checker; ba câu tăng/giảm cần transition với snapshot
   pre/post hoặc SSA. Đây là mở rộng loại nghĩa được kiểm tra, không phải
   nới audit rồi coi điều kiện được test là invariant. Tách riêng wording
   “assertion never triggered” nếu chưa rõ đang nói không thực thi hay không lỗi.
5. **Repair chỉ sửa biểu diễn theo nguồn.** Giữ nguyên CoT và source spans;
   lưu từng phiên bản trước/sau, kiểm tra tương đương và cùng cohort. Không
   sửa predicate theo phản ví dụ chỉ để làm claim thành VERIFIED.

## Phạm vi kết quả thử sửa

Đã chọn thủ công 10 ứng viên UNKNOWN để thử các bản biểu diễn rà soát.
Cả 10 có phương án được Z3 VERIFIED. Có 11 lần thử dương vì ứng viên max
được thử cả bản ba đối số (lỗi translator) và bản hạ hai đối số (VERIFIED).
Hai đối chứng cố tình làm sai nghĩa đều COUNTEREXAMPLE, replay thành công.
Ngoài ra còn một ví dụ chuẩn hóa `(ok == 0) is False` thành `not(ok == 0)`
được VERIFIED, nằm trong cùng 10 ứng viên nói trên.

Đây là bằng chứng hướng sửa có hiệu quả trên ví dụ, **không phải kết quả
repair tự động trên cả 55**. Không cập nhật Accuracy 25% hoặc baseline cũ từ
các ví dụ được chọn bằng tay, và chưa thay đổi pipeline sản xuất. Đo mức
giảm UNKNOWN thực tế cần cài đặt repair rồi chạy lại trên cùng CoT/cohort.

Các tệp `unknowns.json`, `summary.json`, `reviewed_trials.json` lưu lần lượt
55 trường hợp, phân nhóm và toàn bộ đầu vào/kết quả Z3/replay của thử nghiệm.

```sh
python tools/analyze_narrative_unknowns.py \
  --out-dir results/narrative_unknown_analysis
```
