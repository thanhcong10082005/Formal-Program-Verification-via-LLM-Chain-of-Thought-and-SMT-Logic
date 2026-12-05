# AST-Anchored Neuro-Symbolic Verification Framework

Kiểm chứng mô tả của LLM về hành vi chương trình Python. Pipeline đối chiếu
mỗi câu với biểu thức Python tương ứng, gắn biểu thức vào vị trí AST, rồi dùng
Z3 để chứng minh hoặc tìm phản ví dụ. Phản ví dụ được chạy lại trước khi kết luận.

- [Benchmark mô tả hành vi](benchmarks/behavior_250/README.md) chứa 750 câu trên
  250 chương trình, nhãn tham chiếu và kết quả của sáu phương pháp.
- [Chương trình benchmark](dataset_250/) và [danh sách mẫu](dataset_250/program_ids_250.json).
- [Pipeline](src/astverifier/core/) và [script dòng lệnh](tools/).

Cài đặt với `python -m pip install -e '.[dev]'`. Chạy kiểm thử với `python -m pytest`.

Benchmark khẳng định cũ nằm trên nhánh `archive/assert-benchmark-250`.
[Báo cáo](report/main.pdf) trình bày phương pháp và kết quả của benchmark mô tả hành vi.
