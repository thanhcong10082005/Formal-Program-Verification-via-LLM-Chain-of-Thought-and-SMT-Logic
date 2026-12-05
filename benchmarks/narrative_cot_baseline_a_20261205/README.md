# Baseline A trên 15 CoT tự nhiên cố định

Chạy `SatLMDirectBaseline` hiện có trên cùng cohort của
`../narrative_cot_baselines_20261205`: 72 đoạn trích nguyên văn và 15 CoT toàn văn.
Không sinh lại CoT, không thay đoạn trích và không dùng biểu thức của Proposed.

## Kết quả thực chạy

Hoàn tất **87/87** đơn vị, không còn request lỗi; hash CoT/cohort và source
runner/baseline khớp cấu hình. Các giá trị sau là phần trăm, cùng quy tắc
UNKNOWN → FALSE và TRUE là lớp dương như lượt baseline trước.

| 72 đoạn trích | Accuracy | F1 TRUE | Macro-F1 |
| --- | ---: | ---: | ---: |
| Proposed hiện tại | 25,00 | 38,64 | 21,10 |
| Baseline A | 66,67 | 79,66 | 43,68 |
| Direct / Trace Judge | 98,61 | 99,30 | 49,65 |
| Luôn TRUE | 98,61 | 99,30 | 49,65 |

A có TP=47, FP=0, TN=1, FN=24. Dự đoán thô: 47 TRUE, 9 FALSE,
16 UNKNOWN (đều lỗi dịch). **TN duy nhất là UNKNOWN được quy về FALSE**
cho `loops/p0080.py` ID6; không có phản ví dụ SMT xác nhận đoạn FALSE đó.
Cả 9 nhãn FALSE từ solver đều bác bỏ nhầm đoạn có tham chiếu TRUE.

| 15 CoT toàn văn | Accuracy | F1 TRUE | Macro-F1 |
| --- | ---: | ---: | ---: |
| Proposed hiện tại | 26,67 | 15,38 | 25,34 |
| Baseline A | 60,00 | 72,73 | 48,86 |
| Direct Judge | 80,00 | 88,89 | 44,44 |
| Trace Judge | 86,67 | 92,31 | 71,15 |

A có TP=8, FP=2, TN=1, FN=4; dự đoán thô 10 TRUE, 4 FALSE,
1 UNKNOWN. Nó bỏ sót hai CoT sai ở `arithmetic/p0026.py` và `loops/p0080.py`;
CoT sai được phát hiện là trường hợp wording-sensitive `conditionals/p0011.py`.
Loại trường hợp này: A Accuracy=57,14%, F1 TRUE=72,73%, Macro-F1=36,36%.

Ví dụ lỗi dịch còn lại: đoạn thật “The critical constraint is the assertion on
line 5: `assert r <= 9`.” ở `arithmetic/p0026.py` chỉ mô tả câu lệnh trong code,
nhãn tham chiếu TRUE. A trả COUNTEREXAMPLE/FALSE; phản ví dụ của công thức
không phải bằng chứng câu mô tả code này sai. Xem checkpoint tương ứng.

Kết quả cho thấy bản naive này bao phủ nhiều câu TRUE hơn Proposed hiện tại
trên cùng đoạn trích, nhưng vẫn kém Judge về F1 TRUE và gặp lỗi bảo toàn nghĩa.
Tập lệch lớp mạnh và TN từ UNKNOWN không cho phép suy ra A phát hiện lỗi CoT tốt.

## Giao thức

- TokenLab, model `MiniCPM-V-4.7-35B-A3B`, seed 42, temperature 0,
  reasoning_effort none, tối đa 3.000 token/phản hồi, 10 request/phút kể cả retry, 2 worker.
- Mỗi truy vấn chứa code, miền input nguyên `[-12,12]`, câu nguồn và toàn CoT để
  giải quyết ngữ cảnh. Không cung cấp nhãn tham chiếu, nhãn Proposed, biểu thức
  trích xuất hay trace CPython cho model.
- Bản điều chỉnh chỉ bổ sung ngữ cảnh cho đầu vào ngôn ngữ tự nhiên: vị trí và
  thời điểm phải được model suy ra từ câu; mô tả phép gán là tác động của phép
  gán; mô tả code kiểm tra/assert không tự động có nghĩa điều kiện luôn đúng.
  CoT toàn văn yêu cầu mã hóa mọi khẳng định, không chỉ kết luận cuối.
- Giữ nguyên solver của Baseline A: LLM sinh SMT-LIB2 và claim; Z3 kiểm tra tính
  nhất quán rồi tìm phản ví dụ. Cho phép đúng một lần sửa bản dịch khi gặp
  `TRANSLATION_ERROR`, như implementation A mặc định. Không có neo AST hoặc
  replay phản ví dụ của baseline này.
- A hiện không có nhánh quyết định reachability riêng. Ràng buộc không chứa
  trạng thái tới được claim được ghi `TRANSLATION_ERROR`, không tự nâng thành
  kết luận đúng về dòng chết. Đây là giới hạn có sẵn, không sửa trong lượt chạy.
- Dự đoán thô: VERIFIED → TRUE, COUNTEREXAMPLE → FALSE, còn lại → UNKNOWN.
  Metrics dùng cùng quy tắc của cohort: UNKNOWN → FALSE, TRUE là lớp dương,
  zero-division bằng 0. Trạng thái thô vẫn được lưu để phân biệt bác bỏ với lỗi
  dịch/chưa kết luận.

Đây là bản điều chỉnh của Baseline A cho lời giải thích tự nhiên, không phải
phép tái lập điểm số bài SatLM. Kết luận SMT vẫn phụ thuộc việc model dịch đúng
code và câu nguồn; không có audit ngữ nghĩa độc lập hay replay để bảo đảm điều đó.

## Artifact và tái chạy

- `run_config.json`: cấu hình, hash cohort và source runner/baseline.
- `checkpoints/`: prompt, phản hồi thô, token, SMT, kết quả mỗi truy vấn.
- `predictions.json`: dự đoán thô của 87 đơn vị, lỗi request nếu có.
- `metrics.json`: confusion matrix và metrics trên cùng tham chiếu hiện có;
  chép bảng baseline cũ để đối chiếu, kèm phân tích loại trường hợp wording-sensitive.

```sh
python tools/run_narrative_baseline_a.py \
  --out-dir benchmarks/narrative_cot_baseline_a_20261205 \
  --api-key-file amdapi.txt --rpm 10 --workers 2 \
  --reuse-completed-from benchmarks/narrative_cot_baseline_a_rpm30_partial_20261205
```

Nhãn tham chiếu là bản agent rà soát nghĩa của cohort trước, không phải đánh giá
độc lập của con người. Tập 72 đoạn gồm 71 TRUE và chỉ 1 FALSE; cần đọc F1 TRUE
cùng Macro-F1 và confusion matrix. Chấm cả CoT có 12 TRUE và 3 FALSE, trong đó
`conditionals/p0011.py` nhạy với cách hiểu câu; có thống kê loại riêng trường hợp đó.

Lượt đầu ở 30rpm gặp HTTP429 (server báo tối đa 20rpm/tài khoản).
Đã giữ toàn bộ lần thử ở thư mục `../narrative_cot_baseline_a_rpm30_partial_20261205`;
chạy tiếp ở 10rpm và tái sử dụng các checkpoint hoàn tất, không gọi lại những mục đó.

Lượt 10rpm có 8 request lỗi DNS tạm thời, được giữ tại
`network_failures_attempt1.json`. Chạy bù riêng 8 mục đó và dùng lại 79 checkpoint
đã hoàn tất. `predictions.json` cuối không còn lỗi. Tổng cộng 114 phản hồi model
được giữ ở hai thư mục (gồm các lần sửa), 140.689 input token và 29.002 output
token được endpoint báo cáo; không bao gồm request mạng thất bại không có usage.
