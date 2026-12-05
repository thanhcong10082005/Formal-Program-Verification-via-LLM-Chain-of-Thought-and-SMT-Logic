# CoT tự nhiên trên cùng 15 chương trình — 2026-12-05

Chạy thật bằng TokenLab (`https://api.tokenlab.amd.com/v1`), model
`MiniCPM-V-4.7-35B-A3B`, giới hạn chung 30 request/phút, gồm cả retry.
Dùng đúng danh sách 15 chương trình của lượt `unreachable_pilot_15_20261205`.
Miền input nguyên `[-12,12]`; replay Python và loop target/Spacer được bật.
Không có request Gemini trong lượt này. Khóa API không nằm trong kết quả.

## Quy trình

1. Sinh một đoạn giải thích code tự nhiên, liên hệ với dòng code, các nhánh,
   vòng lặp và phần có thể/không thể chạy. Không yêu cầu danh sách claim, công
   thức, JSON hay số lượng câu cố định. Prompt gợi ý khoảng 150–300 từ.
2. Giữ nguyên đoạn giải thích rồi gọi riêng bước trích xuất số lượng claim
   tùy nội dung. Mỗi ứng viên phải có đoạn trích nguyên văn liên tục trong CoT,
   loại STATE/UNREACHABLE, anchor và biểu thức. Phát biểu không biểu diễn được
   được ghi vào `omissions`. Không sửa CoT hoặc biểu thức bằng tay.
3. Kiểm tra provenance, cú pháp, và đối chiếu ngữ nghĩa với biểu thức thực tế
   sẽ gửi tới Z3, gồm điều kiện và thời điểm trước/sau dòng code. Chỉ chấp nhận
   UNREACHABLE khi có phát biểu tường minh về statement không chạy.
4. Chấm ứng viên qua cổng trích xuất bằng pipeline hiện tại. Counterexample
   cần replay thành công. Timeout/unsupported/lỗi trích không bị ép thành SAI.

## Kết quả cuối

Hoàn tất **15/15 chương trình**, không có lỗi JSON/API còn mở. Sinh được
15 đoạn CoT, trích ra **77 ứng viên** và ghi riêng 15 phát biểu bị bỏ qua.
Các ứng viên không tương đương các fact đã được xác nhận trích đúng.

| Bước | Số lượng |
| --- | ---: |
| Ứng viên trích xuất | 77 |
| Bị chặn ở bước trích/đối chiếu | 59 |
| Qua cổng trích xuất | 18 |
| Bị Anchor Gate từ chối do biến chưa được gán tại anchor | 1 |
| Chấm được ĐÚNG/SAI | 17 |
| ĐÚNG | 17 |
| SAI | 0 |
| Chưa kết luận, gồm lỗi trích và unsupported | 60 |

Trong 17 claim được chấm có **8 STATE ĐÚNG và 9 UNREACHABLE ĐÚNG**.
Chín claim UNREACHABLE khớp oracle CPython độc lập; vét cạn toàn miền của cả
15 chương trình gồm **48.951 tổ hợp input**, không có input chưa chạy xong.
Oracle độc lập này chỉ kiểm tra khả đạt, không gán nhãn ngữ nghĩa toàn bộ CoT
hoặc xác nhận độc lập mọi state predicate.

59 trường hợp bị chặn gồm 34 không qua audit ngữ nghĩa, 15 biểu thức sai cú
pháp Python (đáng chú ý dùng `implies`/`=>` dù prompt đã cấm), 5 không có đoạn
trích nguyên văn khớp CoT, 3 thiếu bằng chứng tường minh dòng chết, 1 dịch sự
sai của guard thành hằng `False`, và 1 dùng toán tử `is` ngoài subset.
Ba trường hợp thiếu bằng chứng dòng chết gồm hai câu chỉ nói guard luôn sai
và một câu dùng từ “assertion ... will never be triggered”, bị giữ lại vì
wording không phân biệt rõ assertion không được chạy với không phát lỗi.

Độ bao phủ nhị phân hiện tại là **17/77 = 22,1%** ứng viên. Không thể diễn giải
17/17 ĐÚNG thành độ chính xác 100% của toàn bộ CoT. Điểm nghẽn là ánh xạ các
phát biểu về phép gán, điều kiện và thời điểm thành state claim, cùng độ tin
cậy của bước trích xuất/đối chiếu bằng LLM.

## Sửa lỗi trong quá trình chạy, giữ nguyên bằng chứng

Audit ban đầu đã chấp nhận một số mô tả tự nhiên đúng nhưng biểu thức trích
sai: “guard luôn sai” bị dịch thành hằng `False`, hoặc “chương trình kiểm tra
g” bị hiểu thành `g` luôn đúng. Các nhãn SAI từ bản dịch đó không phải bằng
chứng CoT sai. Đã giữ nguyên kết quả tại `initial_audit_results.json` và gọi
lại riêng audit, dùng mệnh đề chuẩn hóa trực tiếp từ biểu thức solver.

Audit mới (`audit_v2`) vẫn để lọt hai trường hợp nhầm guard sai thành dòng
guard chết và một trường hợp hằng `False`. Đã giữ kết quả ở
`pre_evidence_gate_results.json`, thêm cổng bằng chứng cục bộ và chấm lại
offline. Cổng này không sửa biểu thức: nó từ chối suy ra dòng chết từ câu chỉ
nói guard sai, từ chối hằng `False` thay cho sự sai của guard, và giữ lại
wording reachability chưa tường minh. Không có CoT hay ứng viên trích xuất
nào bị sinh lại hoặc chỉnh bằng tay; hash CoT được kiểm tra trước/sau.

## Ví dụ từ CoT thật

Với `unreachable/p0009.py`, model viết:

> At this point, `ax` holds the non-negative absolute value of the input.

Trích `ax >= 0 @L7`, STATE → VERIFIED, ĐÚNG.

> Consequently, the code block inside this `if` statement, specifically the
> assertion on line 8, is unreachable and will never execute.

Trích `False @L8`, UNREACHABLE → UNREACHABLE, ĐÚNG.

Các câu “assigning ... x ... on line 2”, “negating x ... on line 4” cũng được
trích thành ứng viên, nhưng anchor sai thời điểm trước phép gán nên bị giữ
lại, không được tính là CoT SAI.

## So với lượt trước

| Lượt | Chương trình hoàn tất | Ứng viên | ĐÚNG | SAI | Chưa kết luận |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 câu ghép sẵn với biểu thức | 14/15 | 42 | 27 | 8 | 7 |
| CoT tự nhiên rồi trích riêng | 15/15 | 77 | 17 | 0 | 60 |

Nội dung được sinh, số claim, cổng trích xuất và số chương trình hoàn tất đều
khác nhau. Đây không phải so sánh accuracy trên cùng tập claim. Kết quả mới
cho thấy pipeline cần cải thiện độ bao phủ trích xuất khi chuyển sang CoT tự nhiên.

## Tệp và tái chạy

- `narratives.md`: code có số dòng và toàn bộ 15 đoạn CoT nguyên văn.
- `claims.csv`: 77 ứng viên, trích dẫn, biểu thức, audit, verdict và oracle.
- `summary.json`, `comparison.json`: số liệu và so sánh theo chương trình.
- `checkpoints/`: prompt, phản hồi, usage và checkpoint từng stage.
- `run_config.json`, `program_ids.json`: cấu hình và danh sách mẫu.

```sh
python tools/run_narrative_cot_pilot.py \
  --program-ids benchmarks/narrative_cot_pilot_15_20261205/program_ids.json \
  --out-dir results/narrative_cot_new --api-key-file amdapi.txt \
  --base-url https://api.tokenlab.amd.com/v1 --rpm 30

python tools/summarize_unreachable_pilot.py \
  results/narrative_cot_new/results_fixed.json --out-dir results/narrative_cot_new
```

Dùng output mới để sinh lượt mới. Với output đã có, narrative và extraction
được giữ nguyên, các stage thành công được tái sử dụng. Kết quả tổng hợp cuối
được đánh dấu `audit_v2` và `explicit_dead_statement_and_false_guard_v1`.
