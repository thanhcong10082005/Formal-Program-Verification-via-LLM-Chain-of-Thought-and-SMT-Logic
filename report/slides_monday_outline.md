# Dàn ý slide: preview với giảng viên, thứ Hai 07/12/2026 (nộp cuối: thứ Sáu 11/12)

Nguồn số liệu: `results/reasoning_audit/` và `results/benchmark_250/`. "Vòng đầu" là trạng thái trước phản hồi. "Bước" là một claim trung gian do LLM đề xuất.

## Slide 1. Chúng em đã xây gì

- Kiểm chứng assert trên tập con Python số nguyên: AST, thực thi ký hiệu, Anchor Gate, Z3.
- Z3 hai truy vấn (khả đạt, rồi tính đúng), bất biến vòng lặp với k-induction, replay phản ví dụ trên CPython.
- LLM (MiniCPM-V-4.7-35B-A3B) chỉ đề xuất trace và claim; phán quyết do solver và replay đưa ra.
- Benchmark: 250 chương trình, mỗi chương trình một assert gốc (110 VERIFIED, 110 COUNTEREXAMPLE, 30 UNREACHABLE), so với 14 baseline A–N.

**Hình đề xuất:** sơ đồ kiến trúc ở chương 4 (`fig:system_architecture`), tô khác màu phần LLM và phần solver.

**Lời thoại:** Đây là hệ thống chúng em đã xây, trong đó LLM là bộ sinh đề xuất không được tin cậy. Hôm nay chúng em không trình bày nó như một bộ kiểm chứng "đạt điểm cao hơn", mà giải thích vì sao chúng em đổi trọng tâm.

## Slide 2. Nhìn thẳng vào kết quả: 100% không phải đóng góp

- Proposed đạt 250/250; nhưng nhãn chuẩn dùng cùng họ công cụ (Z3/Spacer và CPython), nên **100% là kết quả được kỳ vọng**.
- Phán quyết trên assert gốc là câu trả lời của Z3, không phải của LLM.
- Thực thi ký hiệu không dùng LLM (baseline L) đã đạt 201/250 = 80,4%.
- **Chưa chạy ablation LLM bật/tắt trên cùng phiên bản mã**, nên chưa đo được LLM đóng góp gì vào độ chính xác cuối.
- Bảng so sánh chỉ nên đọc là "phương pháp dựa vào LLM so với phương pháp neo vào solver", không phải "thắng 14 phương pháp".

**Bảng đề xuất:** rút gọn từ `results/benchmark_250/summary.csv`: Proposed 100,0%; L 80,4%; F (Agentic) 80,0%; H (Self-Refine) 78,4%; D (LLM-as-a-Judge) 72,4%. Chú thích dưới bảng: "nhãn và Proposed dùng chung solver".

**Lời thoại:** Chúng em muốn tự nêu điểm yếu này trước: con số 100% không chứng minh được tính mới. Chương 6 có ghi một lượt cục bộ không LLM cũng đạt mức tương tự, nhưng chưa xác nhận hai lượt dùng cùng phiên bản mã. Vì vậy câu hỏi đáng nghiên cứu hơn là lý luận của LLM đúng đến đâu.

## Slide 3. Hướng mới: dùng khung hình thức để audit từng bước suy luận

- Mỗi claim được neo vào nút AST và được gán nhãn: verified / counterexample (kèm input) / unreachable / unsupported / translation error / unknown.
- Khoảng trống (phát biểu hẹp): nhiều benchmark phổ biến chỉ chấm đáp án cuối; công trình gần đây đã chấm bước trung gian, chủ yếu theo một lần thực thi và định dạng định sẵn, hoặc kiểm tra hình thức trên cấu trúc, nhiệm vụ hay ngôn ngữ khác.
- Trong phạm vi tìm kiếm của chúng em (một phiên, đến 12/2026), **chưa thấy** công trình kết hợp: khẳng định có cấu trúc do LLM tự chọn + Python + neo AST + Z3 theo từng khẳng định + replay bằng CPython.
- Không tuyên bố ý tưởng "solver chấm bước" hay "verdict đúng, lý luận sai" là mới; điểm khác biệt nằm ở tổ hợp và số đo thực nghiệm.
- Giới hạn lớn: **auditor hiện chưa sound trên vòng lặp** (slide 4).

**Bảng đề xuất:** 4 công trình gần nhất theo `literature_check.md`: Equivalence Proofs (arXiv 2611.36678; cvc5, khung chứng minh và replay bằng trình thông dịch tham chiếu); Towards Verified Code Reasoning (2509.26546; Datalog); VERA "Correct Verdicts, Flawed Reasoning" (2610.06366; AST + LLM judge, không SMT); CES (2510.15079; Python, so với thực thi). Cột: kiểm gì, hình thức hay không, khác đề tài ở đâu.

**Lời thoại:** Khi kiểm tra tài liệu, chúng em thấy phát biểu khoảng trống ban đầu quá rộng nên đã thu hẹp. Hướng này đang có nhiều bài mới, các bài trên mới được đọc chủ yếu qua abstract hoặc một phần, và chúng em sẽ đọc kỹ, tìm lại trước khi nộp.

## Slide 4. Kết quả sơ bộ RQ1: 885 bước, 24,4% bị Z3 bác bỏ ở vòng đầu

| Phán quyết vòng đầu | Số bước | Tỷ lệ |
|---|---|---|
| VERIFIED | 442 | 49,9% |
| COUNTEREXAMPLE | 216 | **24,4%** |
| UNKNOWN_TIMEOUT | 99 | 11,2% |
| UNSUPPORTED | 92 | 10,4% |
| TRANSLATION_ERROR | 21 | 2,4% |
| UNREACHABLE | 15 | 1,7% |

- 216/885 = 24,4% (Wilson 95%: 21,7–27,3); trên 658 bước quyết định được: 32,8%. Vòng lặp 30,5%, số học 16,7%, rẽ nhánh 16,8%, nhóm unreachable 3,7%.
- Sau phản hồi còn 135 = 15,3%; **đây không phải tỷ lệ lỗi của LLM**.
- **Auditor chưa sound:** thực thi bác được 44/523 claim VERIFIED cuối cùng (34/442 ở vòng đầu); cả 44 nằm trên vòng lặp (header 32/164, thân 12/59).
- Một phần "sai" là đặt nhầm dòng: nếu bỏ qua 29 trường hợp như vậy còn 187/885 = 21,1%.
- UNSUPPORTED chưa có nghĩa là bịa: 78/92 dùng biến được gán ngay trên dòng đó; **chưa có audit của người**.

**Hình đề xuất:** `results/reasoning_audit/fig1_step_verdicts.png` (đúng số vòng đầu). Hình dự phòng: `fig2_false_steps_by_location.png` (sau vòng lặp 57/136 = 41,9%; vị trí bị nhiễu bởi category).

**Lời thoại:** Gần một phần tư số bước bị Z3 bác bỏ ở vòng đầu; 135/135 phản ví dụ còn lại ở trạng thái cuối tái hiện được trên CPython, còn phản ví dụ gốc của 81 bước đã sửa thì không được log. Chiều ngược lại thì chưa an toàn: một số claim vòng lặp được báo VERIFIED nhưng sai khi chạy thật, do header chỉ được kiểm ở lần vào đầu tiên và claim trong thân được kiểm trên trạng thái thoát vòng. Vì vậy nhãn VERIFIED trên vòng lặp hiện chưa dùng được như một bảo đảm.

## Slide 5. Câu hỏi nghiên cứu mới và thí nghiệm

| RQ | Câu hỏi | Trạng thái |
|---|---|---|
| RQ1 | Bước suy luận sai, rỗng, không neo được bao nhiêu? | Có số sơ bộ (slide 4) |
| RQ2 | Verdict cuối đúng thì lý luận còn sai bao nhiêu? | **Chỉ có proxy khác lượt chạy** |
| RQ3 | Bước sai có dự báo verdict sai? Tập trung ở đâu? | Proxy: **chưa xác lập liên hệ** với baseline chính; có số theo vị trí |
| RQ4 | Phản hồi bằng phản ví dụ có sửa được bước sai? | **Chưa chạy** (script đã chuẩn bị, mới thử với LLM giả) |
| RQ5 | Kết quả có giữ ở model nhỏ hơn? | **Chưa chạy** |

- Proxy với baseline chính D (khai báo trước khi ghép dữ liệu, 220 chương trình, bỏ nhóm unreachable): trong các verdict đúng, 93/181 = 51,4% đi cùng chương trình có bước sai.
- Tỷ lệ verdict sai: 25/118 (có bước sai) so với 14/102 (không có); chênh 7,5 điểm, CI 95% [-2,8; 17,3], Fisher p = 0,16.
- Bước và verdict đến từ **hai lượt sinh khác nhau**, nên không kết luận được về faithfulness hay nhân quả.
- Ablation cần chạy: LLM tắt / bật không phản hồi / bật có phản hồi, log thêm verdict trong cùng lượt gọi.

**Bảng đề xuất:** bảng RQ ở trên, thêm sơ đồ 3 nhánh ablation.

**Lời thoại:** Log hiện tại không có verdict của LLM trong cùng lượt sinh claim, nên con số 51,4% chỉ là proxy và không được đọc là "đúng vì lý do sai". Lượt chạy mới yêu cầu thêm verdict nên prompt thay đổi; đó là một thí nghiệm mới, không phải bản lặp của lượt cũ.

## Slide 6. Kế hoạch đến 11/12

| Ngày | Việc |
|---|---|
| T2 07/12 | Preview: khung mới, RQ1 sơ bộ, xin ý kiến |
| T3 08/12 | Sửa lỗi soundness vòng lặp (hoặc quyết định công bố như giới hạn); chạy ablation LLM bật/tắt, RQ4; RQ5 với model nhỏ (ví dụ qwen3.5:4b qua Ollama) |
| T4 09/12 | Người audit mẫu 50 claim UNSUPPORTED; viết lại chương 1, 3, 6 |
| T5 10/12 | Chương 7, tóm tắt, hình; đọc lại tài liệu liên quan; build PDF |
| T6 11/12 | Nộp |

- Ưu tiên nếu thiếu thời gian: soundness và ablation LLM bật/tắt trước, RQ5 sau.
- Mục tiêu mở rộng (chương trình vòng lặp khó hơn) chỉ làm nếu còn thời gian.
- Cần giảng viên cho ý kiến: chấp nhận đổi trọng tâm và bộ RQ mới hay không.

**Hình đề xuất:** timeline ngang 07–11/12, đánh dấu việc chưa chạy.

**Lời thoại:** Chúng em còn bốn ngày sau buổi này nên xếp việc theo mức ảnh hưởng đến tính trung thực của kết luận. Nếu một thí nghiệm không kịp, báo cáo sẽ ghi rõ là chưa chạy.

## Câu hỏi giảng viên có thể hỏi

1. **100% có ý nghĩa gì?** Gần như chỉ là kiểm tra nhất quán: nhãn và phương pháp dùng chung solver nên kết quả này được kỳ vọng. Chúng em không xem đó là đóng góp.

2. **Bỏ LLM đi thì sao?** Chưa có ablation trên cùng phiên bản mã. Trong hướng mới, LLM là đối tượng được đo.

3. **Lấy gì tin auditor?** Chưa thể tin hoàn toàn: 44/523 claim VERIFIED bị thực thi bác bỏ, đều trên vòng lặp. Không claim nào trong 300 claim VERIFIED trên dòng thẳng, nhánh hoặc sau vòng lặp bị bác, nhưng tìm không thấy vi phạm không phải là chứng minh. Ngoài ra 26/99 bước UNKNOWN_TIMEOUT sai khi chạy thật.

4. **24,4% hay 15,3%?** 24,4% là vòng đầu và là số chính. 15,3% là sau phản hồi.

5. **Claim tầm thường có làm lệch số không?** Bỏ 22 tautology: 216/863 = 25,0%. Bỏ thêm 105 bản sao giá trị ban đầu: 216/758 = 28,5%. Bỏ 127 claim lặp lại assert: 179/758 = 23,6%.

6. **Bước sai có làm verdict sai không?** Chưa xác lập được với baseline chính (p = 0,16; Holm p = 0,40). Cả sáu ước lượng theo category đều dương, nhưng chỉ M còn ý nghĩa sau hiệu chỉnh Holm; M không được khai báo trước, và phân tầng thêm theo nhãn làm mọi ước lượng yếu đi.

7. **Vòng phản hồi có sửa được lỗi không?** Chỉ có quan sát: 81/212 bước gửi đi trở thành VERIFIED, nhưng trong 81 claim đó có 7 tautology và 10 bị thực thi bác bỏ; nhiều claim có vẻ được làm yếu đi hơn là sửa. Chưa có so sánh bật/tắt.

8. **Đây có phải công trình đầu tiên?** Chúng em không tuyên bố vậy. Chỉ nói là chưa thấy tổ hợp cụ thể này trong phạm vi đã tìm, và chưa rà soát có hệ thống.

9. **Chạy thử ngẫu nhiên chưa đủ sao, cần gì Z3?** Chưa có so sánh đầy đủ để trả lời. Hiện thực thi còn bắt được lỗi mà pipeline bỏ sót trên vòng lặp; cần đo cả chiều ngược lại.

10. **Claim dịch sang SMT có đúng ý LLM không?** Chưa có mẫu do người gán nhãn để đo độ chính xác của bước dịch. Claim cũng bị chấm theo ngữ nghĩa "trước khi chạy dòng", nên lỗi đặt dòng bị tính như lỗi giá trị.

11. **Tổng quát hóa được không?** Chưa: một model, một lượt chạy, tối đa 4 claim mỗi chương trình (không phải toàn bộ chuỗi suy luận), các bước trong cùng chương trình không độc lập, dữ liệu là tập con Python số nguyên.

12. **Kết quả có tái lập được không?** Phân tích audit chạy offline và tất định. Tuy nhiên lượt benchmark gốc dùng commit nền cộng bản vá cục bộ, nên `src/` hiện tại có thể khác mã đã sinh log.
