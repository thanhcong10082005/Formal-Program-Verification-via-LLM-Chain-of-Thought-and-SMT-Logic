# AST-Anchored Neuro-Symbolic Verification Framework

Kiểm chứng mô tả của LLM về hành vi chương trình Python. Pipeline đối chiếu
mỗi câu với biểu thức Python tương ứng, gắn biểu thức vào vị trí AST, rồi dùng
Z3 để chứng minh hoặc tìm phản ví dụ. Phản ví dụ được chạy lại trước khi kết luận.

- [Benchmark mô tả hành vi](benchmarks/behavior_250/README.md) chứa 750 câu trên
  250 chương trình, nhãn tham chiếu và kết quả của sáu phương pháp.
- [Chương trình benchmark](dataset_250/) và [danh sách mẫu](dataset_250/program_ids_250.json).
- [Pipeline](src/astverifier/core/) và [script dòng lệnh](tools/).

Cài đặt với `python -m pip install -e '.[dev]'`. Chạy kiểm thử với `python -m pytest`.

Claim dòng chết dùng `{"line": L, "kind": "UNREACHABLE", "expression": "False"}`
trong `run_pipeline(..., suggested_claims=[...])`; pipeline ép biểu thức về `False`
và kiểm tra khả đạt tại chính L. `kind` mặc định là `STATE`, kể cả khi biểu thức
là `False`. Kết quả giữ verdict Z3 trong `status` và thêm `aligned`: với claim
`UNREACHABLE`, dòng chết là `true`, dòng có chạy là `false`; với `STATE`, chỉ
`VERIFIED` là `true` (state claim tại dòng chết là `false`). Timeout, unsupported
và lỗi dịch có `aligned=null`, không bị ép thành nhãn nhị phân.

Pilot nhận câu tường minh như `Line 8 is unreachable.` hoặc `Execution never
reaches line 8.` và chuyển thành claim trên; không suy ra reachability từ câu
phủ định guard. Chạy pilot bằng thư mục `--out-dir` mới để tránh cache prompt cũ.
Miền input của pilot vẫn là `[-12,12]`; khi gọi pipeline trực tiếp, truyền miền
bằng `precondition`.

Benchmark khẳng định cũ nằm trên nhánh `archive/assert-benchmark-250`.
[Báo cáo](report/main.pdf) trình bày phương pháp và kết quả của benchmark mô tả hành vi.
