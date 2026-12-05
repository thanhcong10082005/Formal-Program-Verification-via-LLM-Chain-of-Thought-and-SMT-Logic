# Baseline trên CoT tự nhiên cố định — 2026-12-05

Giữ nguyên 15 CoT và các ứng viên đã lưu ở commit `2c780129`; không sinh hoặc sửa CoT. Dùng TokenLab/MiniCPM-V-4.7-35B-A3B, giới hạn chung 30 request/phút cho mọi worker và retry. Các đối chứng đều nhận nguyên văn toàn bộ CoT và code để giải quyết ngữ cảnh; không nhận biểu thức trích xuất, nhãn Proposed hoặc nhãn tham chiếu. Chỉ Trace judge nhận thêm ba trace mẫu CPython (input đồng nhất 0, -12, 12).

## Quy tắc và đơn vị đánh giá

- Theo lựa chọn của người dùng: dự đoán **UNKNOWN → FALSE** trước khi tính confusion matrix. UNKNOWN không tự động là một lỗi nếu nhãn tham chiếu cũng FALSE. TRUE là lớp dương; zero-division được quy về 0.
- Trong 77 ứng viên cũ, 5 đoạn trích không xuất hiện nguyên văn trong CoT. Loại cùng 5 trường hợp khỏi mọi phương pháp và lưu danh sách trong `cohort.json`; còn **72 đoạn trích có provenance**. Không coi đoạn bịa bởi extractor là phát biểu của model.
- Nhãn tham chiếu đánh giá lời tiếng Anh trong toàn bộ ngữ cảnh, không đánh giá biểu thức dịch sai. Mô tả phép gán là mô tả tác động sau phép gán; “code kiểm tra/assert g” không có nghĩa g luôn đúng.
- Chấm bổ sung **15 CoT toàn văn** để kiểm tra lỗi ngoài những đoạn mà extractor đã chọn. Với Proposed, tổng hợp thận trọng: chỉ TRUE khi mọi ứng viên gốc đều TRUE; có FALSE thì FALSE; còn lại UNKNOWN, rồi quy UNKNOWN về FALSE. Cách tổng hợp này không chứng minh extractor bao phủ toàn CoT.

## Nhãn tham chiếu

`reference.json` là nhãn do agent rà soát từng đoạn và code, có lý do theo ID; không phải nhãn từ biểu quyết baseline, verdict Proposed hay annotation của người đánh giá độc lập. `reference_checks.json` lưu kiểm tra khả đạt CPython vét cạn 48.951 tổ hợp input, kiểm tra AST cho while-else và các phản ví dụ. Kiểm tra khả đạt không tự động xác nhận mọi nghĩa ngôn ngữ tự nhiên; phần đó đã được rà soát riêng.

Tập cấp đoạn trích có **71 TRUE, 1 FALSE**. Đoạn FALSE là `loops/p0080.py`, ID6: trong ngữ cảnh CoT, model mô tả while-else như nhánh else của if chạy mỗi vòng. Thực tế với n=2, nd_1=0, L10 chạy hai lần nhưng L15-L16 chạy đúng một lần sau vòng lặp. Câu ID7 chỉ nói code “asserts 3*n == x+y”, nên riêng câu đó là TRUE; không suy diễn rằng model đang nói phép assert luôn thành công.

## Metrics trên 72 đoạn trích

Đơn vị các giá trị dưới đây là %. Precision/Recall/F1 lấy TRUE làm lớp dương; Macro-F1 trung bình F1 của cả hai lớp.

| Phương pháp | Accuracy | Precision | Recall | F1 TRUE | Macro-F1 | UNKNOWN gốc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Proposed | 25.00 | 100.00 | 23.94 | 38.64 | 21.10 | 55 |
| LLM judge trực tiếp | 98.61 | 98.61 | 100.00 | 99.30 | 49.65 | 0 |
| LLM judge + trace | 98.61 | 98.61 | 100.00 | 99.30 | 49.65 | 0 |
| ETF điều chỉnh | 83.33 | 98.36 | 84.51 | 90.91 | 45.45 | 11 |
| ReFEree điều chỉnh | 98.61 | 98.61 | 100.00 | 99.30 | 49.65 | 0 |
| G-Eval điều chỉnh | 98.61 | 98.61 | 100.00 | 99.30 | 49.65 | 0 |
| Luôn TRUE | 98.61 | 98.61 | 100.00 | 99.30 | 49.65 | 0 |

Proposed có TP=17, FP=0, TN=1, FN=54. TN duy nhất đến từ UNKNOWN được quy về FALSE, không phải một phản ví dụ SMT đã xác nhận. Cả bốn Direct judge, Trace judge, ReFEree và G-Eval đều trả TRUE cho toàn bộ 72 đoạn, nên bằng mốc luôn TRUE và đều bỏ sót đoạn FALSE duy nhất. ETF có 11 UNKNOWN, sau ánh xạ tạo 11 FN; nó cũng bỏ sót đoạn FALSE.

Accuracy 98,61% trên tập này không chứng minh bộ chấm phân biệt lỗi tốt: tỷ lệ 71/72 đã đạt được bằng dự đoán hằng TRUE. Macro-F1 và confusion matrix cần được đọc cùng Accuracy.

## Metrics bổ sung trên 15 CoT toàn văn

Tham chiếu theo cách đọc nguyên văn có 12 TRUE, 3 FALSE:

- `arithmetic/p0026.py`: model kết luận chỉ n=-12 hoặc10 gây lỗi, nhưng n=-1 cũng cho r=10 và AssertionError.
- `loops/p0080.py`: giải thích sai while-else và nói assert luôn đúng; n=0, nd_1=0 vẫn vào while-else, x=2,y=1 và assert 0==3 thất bại.
- `conditionals/p0011.py`: câu cuối nói res có thể bằng0 với m=12, trong khi source cho res=1. Trường hợp này nhạy với cách hiểu dấu ngoặc giải thích, nên có phân tích độ nhạy bên dưới.

| Phương pháp | Accuracy | Macro-F1 |
| --- | ---: | ---: |
| Proposed | 26.67 | 25.34 |
| LLM judge trực tiếp | 80.00 | 44.44 |
| LLM judge + trace | 86.67 | 71.15 |
| ETF điều chỉnh | 80.00 | 44.44 |
| ReFEree điều chỉnh | 80.00 | 44.44 |
| G-Eval điều chỉnh | 80.00 | 44.44 |
| Luôn TRUE | 80.00 | 44.44 |

Trace judge phát hiện CoT sai ở loops/p0080.py; nó vẫn bỏ sót arithmetic/p0026.py vì ba trace mẫu không có input -1. Các baseline còn lại trả TRUE cho cả 15 CoT. Các TRUE/FALSE của Proposed sau ánh xạ chủ yếu phản ánh sự từ chối/chưa kết luận của bước trích xuất, không phải bằng chứng nó đã chỉ ra ba lỗi CoT.

Loại riêng trường hợp wording-sensitive conditionals/p0011.py khỏi đánh giá toàn CoT (còn 14, gồm 12 TRUE và2 FALSE): Proposed Accuracy=21,43%, Trace judge=92,86%, các baseline khác và luôn TRUE=85,71%. Chi tiết Precision/Recall/F1/Macro-F1 nằm trong `metrics.json`.

## Các bản điều chỉnh baseline

- ETF: lấy hướng dẫn intent verification từ [mã tác giả ở commit đã ghim](https://github.com/kishanmaharaj/hallucination-in-code-summarisation/blob/e1fba184f38d0b751e5d1bdf770a663d361923d9/Intent-Verification-GPT.ipynb), đổi JAVA thành Python; ánh xạ thực thể qua AST như adapter có sẵn; một entity INCORRECT làm đoạn FALSE, mọi entity CORRECT làm TRUE, còn lại UNKNOWN. Không có entity ánh xạ thì UNKNOWN.
- ReFEree: dùng đủ bốn rubric của [bản phát hành tác giả](https://github.com/bsy99615/ReFEree/blob/main/model.zip), cùng SHA256 `f0e07aad45b6fe862a14877bb95e1c1a14a58b9ab14642a6f0ac0bd6a2868670` như benchmark trước. Giữ cách tổng hợp của adapter repo.
- G-Eval: dùng rubric trong cùng bản phát hành ReFEree; điểm1–2→FALSE,3→UNKNOWN,4–5→TRUE.
- Các rubric được bọc vào định dạng JSON, chấm batch3 chương trình, có toàn CoT làm ngữ cảnh và semantics reachability hai lớp. Đây là bản điều chỉnh cho cohort này, không phải điểm số cấu hình gốc của bài báo.
- Một batch ETF trả thêm khóa __cot__ ngoài các khóa entity-pair yêu cầu. Giữ toàn bộ phản hồi gốc và lấy đúng các khóa cần thiết; không đổi nhãn hoặc gọi API thêm để phục hồi parser.

## Tệp và tái chạy

- `cohort.json`: CoT/đoạn trích cố định, hash, dự đoán Proposed gốc và 5 ứng viên bị loại.
- `reference.json`, `reference_checks.json`: nhãn và bằng chứng.
- `rubrics.json`: rubric upstream và đường dẫn nguồn.
- `predictions/`: prompt, phản hồi thô, trace mẫu và dự đoán đã tổng hợp.
- `metrics.json`: confusion matrix, Accuracy, Precision, Recall, F1 từng lớp, Macro-F1, Balanced Accuracy và phân tích độ nhạy.
- `run_config.json`: cấu hình và hash. Khóa API không được lưu vào artifact.

```sh
python tools/run_narrative_baselines.py \
  benchmarks/narrative_cot_baselines_20261205/cohort.json \
  benchmarks/narrative_cot_baselines_20261205/rubrics.json \
  results/narrative_baselines --api-key-file amdapi.txt --rpm 30 --batch-size 3

python tools/score_narrative_baselines.py \
  benchmarks/narrative_cot_baselines_20261205/cohort.json \
  benchmarks/narrative_cot_baselines_20261205/reference.json \
  results/narrative_baselines/predictions.json \
  results/narrative_baselines/metrics.json
```

Mẫu nhỏ, lệch lớp mạnh, nhãn nghĩa do agent rà soát và cùng họ model sinh/chấm là các giới hạn thực nghiệm. Kết quả mô tả đúng cấu hình end-to-end này; chưa thể suy rộng thành ưu thế tổng quát giữa các phương pháp.
