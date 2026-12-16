# AST-Anchored Neuro-Symbolic Verification Framework

Kiểm chứng mô tả của LLM về hành vi chương trình Python. Pipeline đối chiếu
mỗi câu với biểu thức Python tương ứng, gắn biểu thức vào vị trí AST, rồi dùng
Z3 để chứng minh hoặc tìm phản ví dụ. Phản ví dụ được chạy lại trước khi kết luận.

- [Benchmark mô tả hành vi](benchmarks/behavior_250/README.md) chứa 750 câu trên
  250 chương trình, nhãn tham chiếu và kết quả của sáu phương pháp.
- [Chương trình benchmark](dataset_250/) và [danh sách mẫu](dataset_250/program_ids_250.json).
- [Pipeline](src/astverifier/core/) và [script dòng lệnh](tools/).

Cài đặt với `python -m pip install -e '.[dev]'`. Chạy kiểm thử với `python -m pytest`.

## Web app demo

Chạy `python tools/verification_app.py` rồi mở [http://127.0.0.1:8765](http://127.0.0.1:8765).
Chọn **Điều kiện rẽ nhánh** và bấm claim **Có phản ví dụ** để xem điểm neo ở
dòng 3, đầu vào và trạng thái mà CPython đã tái hiện. Các kết quả mẫu lấy từ
benchmark Proposed và có thể mở ngay khi offline.

- **LLM + Z3** sinh ba mô tả cho mã trong editor, đối chiếu bản dịch và kiểm
  chứng qua pipeline Proposed. Đặt `TOKENLAB_BASE_URL` và `TOKENLAB_API_KEY`
  trong môi trường hoặc `.env` để bật chế độ này.
- **Assert + Z3** kiểm chứng các câu lệnh `assert` trong editor, có thể chạy offline.

Bản demo nhận một hàm Python thuộc tập cú pháp được pipeline hỗ trợ, với từng
tham số là số nguyên trong `[-12, 12]`. Bấm **Phân tích code** hoặc dùng
`Ctrl+Enter` / `⌘+Enter` trong editor để chạy.

Benchmark khẳng định cũ nằm trên nhánh `archive/assert-benchmark-250`.
[Báo cáo](report/main.pdf) trình bày phương pháp và kết quả của benchmark mô tả hành vi.
