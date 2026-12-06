# Khảo sát Roundtrip Autoformalization

Ngày: 2026-12-06. Chỉ đọc paper/mã nguồn và kiểm tra offline; không gọi TokenLab, không chạy lại benchmark, không sửa production source, CoT hoặc reference.

Nguồn: [paper v3](https://arxiv.org/html/2604.25031v3), [mã tác giả](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization). Mã đã đọc tại commit `a0bd0bef6461a66ccb02820ed5d794e755234c5c`, clone riêng trong thư mục tạm. Đây là kiểm tra khả năng tích hợp, chưa phải triển khai hay kết quả tăng F1.

## Cơ chế và ý nghĩa của verdict

`CoT gốc --T1--> F1 --T2--> NL dựng lại --T3--> F2`

Z3 kiểm `Xor(F1,F2)`: UNSAT là tương đương; SAT là khác nghĩa; UNKNOWN/TIMEOUT/ERROR chưa xác nhận tương đương. Khi khác, diagnoser dự đoán tầng lỗi rồi sửa tầng đó và tạo lại các tầng sau. CoT gốc không phải đối tượng sửa. T2/T3 stateless; NL dựng lại là artifact trung gian, không thay CoT đầu vào.

Đây là phép kiểm consistency của bản dịch, tách khỏi phép kiểm claim với chương trình. Sau khi bản dịch được nhận, trusted executor vẫn cần kiểm reachability/non-vacuity và phản ví dụ của claim theo protocol hiện có. `roundtrip_pass` tuyệt đối không được ánh xạ trực tiếp thành `aligned=True`.

Paper v3 đánh giá luật Texas, không phải Python CoT. Ví dụ Traffic/Claude: equivalence 44,7% trước repair lên 85,3% với scoped repair. Đây không phải accuracy/F1 so với nhãn chương trình. GPT cùng-model diagnosis có trường hợp scoped repair kém regenerate; tác giả xác định diagnoser là thành phần nhạy cảm. Chưa có bằng chứng chuyển kết quả sang MiniCPM/TokenLab.

## Những gì đã kiểm tra trong code

- [`src/roundtrip_processor.py`](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization/blob/a0bd0bef6461a66ccb02820ed5d794e755234c5c/src/roundtrip_processor.py): ba lượt dịch riêng, schema dùng chung; encoding không parse được có vòng sửa cú pháp. Lượt cơ bản cần ba LLM calls.
- [`src/repair/oracle_repair.py`](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization/blob/a0bd0bef6461a66ccb02820ed5d794e755234c5c/src/repair/oracle_repair.py): chọn tầng bằng LLM, hỗ trợ diagnoser khác model. Sửa T1 phải dựng lại T2/T3; sửa T2 dựng lại T3; sửa T3 không dựng lại các tầng trước. Một semantic repair cần 2–4 calls, chưa tính sửa cú pháp/HTTP retries.
- [`src/z3_checker.py`](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization/blob/a0bd0bef6461a66ccb02820ed5d794e755234c5c/src/z3_checker.py): kiểm Boolean-formula equivalence dưới schema chung qua Z3 CLI. SAT trả thông báo tồn tại counterexample, không xuất model cụ thể trong wrapper này. Khi port có thể dùng Z3 Python API hiện có thay vì sao chép wrapper.
- [`src/llm_client.py`](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization/blob/a0bd0bef6461a66ccb02820ed5d794e755234c5c/src/llm_client.py): OpenAI/Anthropic clients; OpenAI constructor chưa có `base_url` trong interface. Tích hợp TokenLab cần adapter và limiter chung bao phủ cả retry. Chưa kiểm tra tích hợp live.
- [`roundtrip_promptNL2SMT.txt`](https://github.com/daneshvar-amrollahi/roundtrip-autoformalization/blob/a0bd0bef6461a66ccb02820ed5d794e755234c5c/config/domains/traffic/prompts/roundtrip_promptNL2SMT.txt): schema/prompt chuyên miền luật, cho phép xấp xỉ khi schema thiếu. Không dùng nguyên prompt này cho đánh giá faithful CoT: claim không biểu diễn đủ phải abstain, không được xấp xỉ rồi xem là tương đương ý gốc.
- NLI trong repo là phân tích bổ trợ, không phải chứng minh semantic equivalence và không tự động giải quyết coverage của toàn CoT.

## Ví dụ thật và kiểm tra offline

Nguồn bất biến: `dataset_250/loops/p0001.py`, quote từ reference đã khóa:

> after the loop finishes, `i` will have increased by `bound_1` and `k` will have decreased by `bound_1`.

Dịch thủ công để minh họa, không phải output của LLM/Roundtrip:

`F1 = (i_exit = i_entry + bound_1) AND (k_exit = k_entry - bound_1)`

`F2 = (i_exit - bound_1 = i_entry) AND (k_exit + bound_1 = k_entry)`

Z3 chạy thật: `Xor(F1,F2)` UNSAT. Tuy nhiên, gọi CPython trên source nguyên vẹn với `(k=0,i=1,bound_1=-1)` cho post-state `i=1,k=0,step_1=0`; claim F1 sai. Kiểm observed-state AND NOT F1 trả SAT. Đây là kết quả đúng mong muốn: bản dịch giữ nguyên claim sai, rồi bộ kiểm chứng chương trình bác bỏ.

Kiểm thêm blind spot: bỏ phần cập nhật k trong cả F1 và F2 vẫn cho roundtrip UNSAT, trong khi XOR giữa đầy đủ quote và bản bỏ k trả SAT. Các công thức minh họa được viết bằng tay; không phải bằng chứng về chất lượng model. Nó chứng minh roundtrip agreement không đủ để bảo đảm clause coverage.

## Cách thử thay module

Giữ trusted `AST -> program states/constraints`. Front-end mới nhận CoT nguyên văn cùng schema symbol/state/point, trả danh sách claim formulas gắn span và metadata point/phase/kind; đó là hợp đồng adapter đề xuất, không phải Python capability có sẵn của paper.

Roundtrip chạy trên claim và scope đã căn chỉnh. Kiểm equivalence trên cùng signature/type/domain và nghĩa vụ, không đưa invariants chương trình vào để che mất chênh lệch nghĩa. Sau đó mới đưa F1 sang code verifier. CODE_TEST/CODE_ASSERT, CONTROL và reachability vẫn cần cách biểu diễn riêng; một Boolean predicate ở trạng thái cuối không thay được mọi loại phát biểu đó.

Ứng viên cần được đánh giá như module mới với cùng CoT/unit/reference và số calls được ghi nhận. Đo riêng parse/grounding coverage, translation fidelity, roundtrip agreement, F1 sau code verification và chi phí. Có negative controls giữ claim sai, đảo phủ định, thiếu conjunct và sai PRE/POST. Không sửa claim theo code counterexample để đạt VERIFIED.

Kết luận: đáng thử như front-end mới có semantic consistency feedback; chưa phải module thay trực tiếp. Chưa triển khai hoặc chạy model trong lượt khảo sát này.
