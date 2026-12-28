# Kịch bản Thuyết trình (12 phút) & Bộ Câu hỏi Phản biện (Q&A)

**Đề tài:** Kiểm Chứng Chương Trình Dựa trên Chuỗi Lý Luận (Chain-of-Thought): Xác Minh Logic Thông qua Dấu Vết Ngôn Ngữ Tự Nhiên  
**Học phần:** Đồ án Chuyên ngành (CO4029) — Khoa KH&KTMT, ĐH Bách khoa TP.HCM  
**GVHD:** TS. Lê Xuân Bách  
**Hội đồng 8L:** TS. Diệp Thanh Đăng (Chủ tịch) · ThS. Dương Đức Tín (Thư ký) · ThS. Trần Thị Ngọc Trâm (Ủy viên)  
**SVTH:** Hứa Thanh Tâm (2313026) · Nguyễn Thành Công (2310373) · Huỳnh A Dũng (2310545)

---

## Định hướng chung của đề tài (Thống nhất cả nhóm trước khi bảo vệ)

- **Định vị sản phẩm:** Đồ án tập trung xây dựng một **pipeline kiểm chứng lõi (core verification engine)** cho các khẳng định hành vi chương trình (Chain-of-Thought) tại dòng `L` — không phải một ứng dụng end-to-end cố định.
- **Đầu ra có cấu trúc do nhóm đề xuất:** Với mỗi đầu vào *(mã Python + khẳng định CoT tại dòng `L`)*, pipeline trả về nhãn kèm bằng chứng/ngữ cảnh rõ ràng:
  - `TRUE`: đã chứng minh đúng trên toàn miền xét.
  - `FALSE (COUNTEREXAMPLE)`: kèm **test case phản ví dụ** đã chạy xác nhận trên CPython.
  - `FALSE (UNREACHABLE)`: dòng `L` là nhánh chết (không có đường thực thi tới được).
  - `UNKNOWN`: dừng sớm an toàn (*fail-safe*) kèm **lý do dừng** (Tầng 1 không đạt đồng thuận dịch hay Tầng 2 vượt giới hạn phân tích).
- **Tách biệt tầng lõi và tầng ứng dụng:** Cách xử lý đầu ra (đặc biệt là khi gặp `UNKNOWN`) thuộc về **chính sách của lớp ứng dụng tích hợp (downstream policy)** tùy mức độ rủi ro thực tế:
  - *Môi trường yêu cầu an toàn cao (VD: CI/CD chặn merge PR):* chặn và yêu cầu kỹ sư review thủ công.
  - *Trợ lý giải thích code trong IDE:* hiển thị cảnh báo mơ hồ hoặc tự động yêu cầu AI diễn đạt lại rõ ràng hơn.

*(Cả 3 thành viên bám chặt định hướng này khi thuyết trình và trả lời Q&A để không bị sa đà vào việc giải quyết mọi bài toán sản phẩm, đồng thời khẳng định rõ giá trị cốt lõi của pipeline.)*

---

## Phần 1: Script thuyết trình mẫu (12 phút — khớp 12 slide trong `slides.html`)

*Gợi ý chia người nói (nếu cả 3 thành viên cùng trình bày):*
- **Thành viên 1:** Slide 1–4 (~4 phút)
- **Thành viên 2:** Slide 5–6 (~2,5 phút)
- **Thành viên 3:** Slide 7–12 (~5,5 phút)

### Slide 1 — Trang bìa *(0:00 – 0:25)*
> "Kính chào Quý Thầy/Cô trong Hội đồng 8L. Em là [Tên], đại diện nhóm gồm Hứa Thanh Tâm, Nguyễn Thành Công và Huỳnh A Dũng, dưới sự hướng dẫn của TS. Lê Xuân Bách. Hôm nay nhóm xin trình bày Báo cáo Đồ án Chuyên ngành CO4029 với đề tài **Kiểm chứng chương trình dựa trên chuỗi lý luận: Xác minh logic thông qua dấu vết ngôn ngữ tự nhiên**. Để mở đầu, em xin đi thẳng vào hai tình huống thực tế ngay sau đây."

### Slide 2 — 1. Đặt vấn đề: Kiểm chứng lời giải thích code của AI *(0:25 – 1:45)*
> "Hiện nay lập trình viên dùng AI rất nhiều để giải thích code và review PR. Tuy nhiên, lời giải thích của AI thường nghe rất hợp lý nhưng lại sai logic ngầm. Nhóm xin lấy hai ví dụ thật từ chính tập dữ liệu của mình.
>
> Ở **Rủi ro 1** (`arithmetic/p0016.py`), chỉ có một dòng chia nguyên `avg = (a + b) // 2`. Khi giải thích, LLM khẳng định trước dòng 5 luôn có `2 * avg == a + b`. Nghe qua thì rất xuôi tai, nhưng chỉ cần thử đầu vào `a = 1, b = 0` thì `avg = 0`, dẫn đến `2 * 0 != 1` do chia nguyên làm mất phần dư.
>
> Ở **Rủi ro 2** (`unreachable/p0009.py`), sau lệnh `ax = abs(x)` là nhánh `if ax < 0:`. Vì trị tuyệt đối luôn không âm, dòng 8 bên trong là **dead code**, không bao giờ chạy. Thế nhưng LLM vẫn giải thích trạng thái biến tại dòng 8 như thật — và đáng chú ý là **cả 6 phương pháp đối chứng đều bị đánh lừa, chấm nhầm là ĐÚNG**.
>
> Từ đó, **ý tưởng cốt lõi** của nhóm là: coi mỗi câu giải thích Chain-of-Thought tại dòng `L` như một **assertion ứng viên**, rồi kiểm chứng tự động bằng **AST, bộ giải SMT và chạy thật CPython**, đồng thời chấp nhận trả về **`UNKNOWN`** theo nguyên tắc *fail-safe* khi không đủ cơ sở kết luận — làm nền tảng cho lớp hậu kiểm tự động đối với trợ lý lập trình AI."

### Slide 3 — 1. Mục tiêu nghiên cứu & Phạm vi *(1:45 – 2:35)*
> "Để đánh giá hướng tiếp cận này, nhóm đặt ra **4 câu hỏi nghiên cứu**:
> - **RQ1:** Độ chính xác tổng thể của kiến trúc 2 tầng có vượt trội 6 phương pháp nền không?
> - **RQ2:** Cơ chế dừng sớm `UNKNOWN` có giúp giữ độ tin cậy gần tuyệt đối khi hệ thống ra quyết định không?
> - **RQ3:** Hệ thống xử lý vòng lặp và phát hiện nhánh `UNREACHABLE` tốt đến đâu?
> - **RQ4:** Việc bỏ phiếu 2/3 đa mô hình ở Tầng 1 có thực sự giảm lỗi hơn tự chấm bằng 1 mô hình không?
>
> Về phạm vi, nhóm đánh giá trên **245 chương trình Python** miền số nguyên `[-12, 12]` với **644 khẳng định CoT** có nhãn chuẩn từ CPython, đóng góp 3 phần: kiến trúc kiểm chứng 2 tầng, bộ dữ liệu chuẩn *behavior_250*, và bộ thực nghiệm đối chiếu."

### Slide 4 — 2. Công trình liên quan & Khoảng trống *(2:35 – 3:50)*
> "Đối chiếu với các công trình liên quan, nhóm khảo sát 6 phương pháp nền tiêu biểu:
> - **G-Eval** dùng LLM chấm theo rubric và thang điểm; **LLM judge trực tiếp** và **kèm vết chạy** để LLM tự đọc mã nguồn và phán đoán.
> - **ReFEree** chấm tính nhất quán của mô tả mã theo tên, kiểu, chức năng; còn **ETF** trích thực thể từ AST rồi ánh xạ sang câu mô tả để LLM kiểm tra.
> - **SatLM** tiến gần hơn tới kiểm chứng hình thức khi để LLM dịch thẳng cả chương trình lẫn câu mô tả sang SMT-LIB2 cho Z3 giải.
>
> **Khoảng trống nghiên cứu** ở đây là: *G-Eval, LLM judge, ReFEree* và *ETF* đều dựa vào suy luận của LLM nên không có bằng chứng hình thức; còn *SatLM* tuy dùng Z3 nhưng thiếu cổng kiểm soát lỗi dịch và không neo vào đúng dòng lệnh trên AST, nên dễ nhầm phản ví dụ với nhánh chết. Hệ thống 2 tầng của nhóm lấp khoảng trống này, đồng thời chấp nhận sự đánh đổi về độ phủ, chi phí gọi 3 LLM và giới hạn miền hữu hạn."

### Slide 5 — 3. Kiến trúc hệ thống đề xuất (2 tầng) *(3:50 – 5:15)*
> "Đây là kiến trúc tổng thể 2 tầng của nhóm. Thay vì để lỗi dịch ngôn ngữ tự nhiên tràn thẳng vào bộ giải hình thức, nhóm tách quy trình làm hai tầng độc lập:
> - **Tầng 1 — Cổng ngữ nghĩa:** Chuẩn hóa câu khẳng định thành biểu thức logic, sau đó **dịch ngược** lại sang ngôn ngữ tự nhiên để kiểm tra xem có bị lệch nghĩa gốc không. Ba mô hình độc lập — **Qwen3.8-27B, DeepSeek-V4-Flash và Gemma-4-31B-IT** — cùng bỏ phiếu theo ngưỡng **2/3**. Nếu không đạt đồng thuận, hệ thống dừng sớm và trả về **`UNKNOWN`**.
> - **Tầng 2 — Neo AST & Giải SMT:** Biểu thức vượt qua Tầng 1 được neo trực tiếp vào đúng dòng `L` trên cây AST Python. Hệ thống kiểm tra **khả năng tới được (reachability)** trước để lọc dead code, rồi mới gọi Z3 giải SMT trên miền `[-12, 12]`.
> - Cuối cùng là **Hậu kiểm bằng CPython thật** nhằm bắt các trường hợp xấp xỉ vòng lặp bị sót nhánh."

### Slide 6 — 3. Minh họa luồng xử lý: `arithmetic/p0016.py` *(5:15 – 6:30)*
> "Để Thầy/Cô dễ hình dung luồng chạy thực tế, em xin chạy lại đúng ví dụ `avg = (a + b) // 2` ở Slide 2 qua 4 bước:
> - **Bước 1 (Tầng 1):** Từ câu CoT trước dòng 5, hệ thống trích xuất biểu thức logic `2 * avg == a + b`.
> - **Bước 2 (Tầng 1):** Biểu thức được dịch ngược để 3 mô hình bỏ phiếu. Câu này đạt đồng thuận từ 2/3 trở lên nên đi tiếp; nếu dịch sai hoặc mơ hồ, hệ thống sẽ dừng ngay ở đây và trả `UNKNOWN`.
> - **Bước 3 (Tầng 2):** Neo biểu thức vào đúng vị trí trước dòng 5 trên AST và kiểm tra reachability trên `[-12, 12]`. Dòng 5 tới được nên chuyển sang bước giải; ngược lại sẽ kết luận ngay `UNREACHABLE`.
> - **Bước 4 (Tầng 2):** Phủ định mệnh đề thành `2 * avg != a + b` để Z3 tìm phản ví dụ, thu được `(a = 1, b = 0)`, sau đó chạy lại trên CPython thật để xác nhận và kết luận **`FALSE (COUNTEREXAMPLE)`**."

### Slide 7 — 4. Bộ dữ liệu `behavior_250` & Thiết lập *(6:30 – 7:30)*
> "Sang phần thực nghiệm, nhóm đánh giá trên bộ dữ liệu **`behavior_250`** gồm **245 chương trình Python** và **644 khẳng định CoT** sinh bởi `MiniCPM-V-4.7-35B-A3B`, trong đó 70,7% là nhãn `TRUE` và 29,3% là `FALSE` (gồm 172 phản ví dụ và 17 ca nhánh chết). Nhóm chương trình có **vòng lặp (`loops`)** chiếm tỷ trọng lớn nhất với **59,8%**.
>
> Về thiết lập đánh giá: nhãn chuẩn được gán hoàn toàn khách quan bằng thực thi thật trên **CPython** trong miền `[-12, 12]`. Nhóm chạy đối chiếu cả **6 phương pháp nền** trên cùng 644 khẳng định và đo theo 4 tiêu chí: độ chính xác tổng thể, độ chính xác khi ra quyết định, độ phủ và khả năng phát hiện `UNREACHABLE`."

### Slide 8 — 4. Kết quả tổng thể trên 644 khẳng định *(7:30 – 8:40)*
> "Đây là kết quả tổng thể trả lời cho RQ1, RQ2 và RQ3:
> - **Về RQ1 (biểu đồ bên trái):** Kiến trúc đề xuất đạt **91,8%** (591/644), bỏ xa phương pháp nền tốt nhất là *LLM judge + trace* (74,8%) tới **17 điểm phần trăm**, và vượt *SatLM* hơn 30 điểm phần trăm.
> - **Về RQ2 (cột phải):** Khi hệ thống ra quyết định (độ phủ **91,9%**, tức 592/644 câu, còn 52 câu dừng ở `UNKNOWN`), độ chính xác đạt **99,8%** — chỉ có **duy nhất 1 lỗi sai** và đặc biệt là **0 False Accept**, nghĩa là không chấp nhận nhầm bất kỳ câu giải thích sai nào.
> - **Về RQ3:** Hệ thống phát hiện trọn vẹn **17/17 nhánh `UNREACHABLE`**, trong khi *SatLM* chỉ đạt 12/17 và thường nhầm phản ví dụ thành nhánh chết."

### Slide 9 — 4. Hiệu năng theo từng nhóm chương trình *(8:40 – 9:30)*
> "Khi tách kết quả theo 4 nhóm chương trình, hệ thống đề xuất là phương pháp duy nhất giữ được mức ổn định **trên 90% ở cả 4 nhóm**.
>
> Điểm bứt phá rõ nhất nằm ở nhóm **`loops`** — vốn chiếm gần 60% bộ dữ liệu: nhóm đạt **91,7%**, vượt *LLM judge + trace* **+23,9 điểm phần trăm** và vượt *SatLM* **+45,2 điểm phần trăm** (chênh tới 174 khẳng định). Ở nhóm `arithmetic` đơn giản, *ReFEree* nhỉnh hơn nhóm 2 câu, nhưng khi gặp vòng lặp thì tụt mạnh xuống còn 60,5%."

### Slide 10 — 4. Ablation cổng ngữ nghĩa & Phân tích lỗi *(9:30 – 10:30)*
> "Để trả lời **RQ4**, nhóm chạy thử nghiệm cắt bỏ ở Tầng 1: nếu thay bỏ phiếu 2/3 bằng tự chấm 1 mô hình (MiniCPM), độ phủ chỉ tăng thêm **1,24 điểm phần trăm** (8 câu), nhưng số lỗi sai lại **tăng gấp 6 lần** (từ 1 lỗi lên 6 lỗi, toàn bộ đều là *false reject* ở vòng lặp). Do đó, bỏ phiếu 2/3 là đánh đổi rất xứng đáng cho độ tin cậy. Trong 52 ca `UNKNOWN`, có 44 ca dừng sớm ngay ở Tầng 1 và 8 ca dừng ở Tầng 2.
>
> Bên phải là hai trường hợp tiêu biểu nhóm phân tích sâu:
> - **Lỗi sai duy nhất (`loops/p0094.py`):** Cấu trúc `if not A` bị dịch nhầm thành `A => False`, và hai mô hình Qwen3.8 cùng Gemma-4 đều duyệt nhầm dù DeepSeek-V4 đã từ chối.
> - **Ca hậu kiểm cứu lỗi (`loops/p0091.py`):** Tóm tắt vòng lặp ban đầu bỏ sót nhánh bỏ qua vòng lặp `if y > 0` nên báo `VERIFIED`, nhưng bước chạy thử CPython với `(0, 0)` đã bắt được vi phạm tại dòng 7 và sửa lại thành `FALSE`."

### Slide 11 — 5. Hạn chế & Kế hoạch 15 tuần kế tiếp *(10:30 – 11:25)*
> "Nhóm thẳng thắn nhìn nhận **3 hạn chế hiện tại**: miền dữ liệu còn giới hạn ở số nguyên `[-12, 12]`, vòng lặp lồng nhau phức tạp chưa có cơ chế sinh bất biến tự động, và việc gọi 3 LLM ở Tầng 1 làm tăng độ trễ.
>
> Bên dưới là **lộ trình 15 tuần** cho giai đoạn Đồ án Tốt nghiệp để giải quyết từng điểm này: mở rộng kiểu dữ liệu và miền kiểm chứng, tích hợp sinh bất biến vòng lặp (*loop invariant*), và thiết kế cơ chế định tuyến thích ứng ở Tầng 1 để giảm chi phí suy luận."

### Slide 12 — 5. Kết luận *(11:25 – 11:50)*
> "Tóm lại, Đồ án Chuyên ngành của nhóm đạt được 3 điểm chính:
> - **Thứ nhất, về đóng góp:** Nhóm đã xây dựng hoàn chỉnh **pipeline kiểm chứng lõi 2 tầng** (Cổng ngữ nghĩa bỏ phiếu 2/3 kết hợp Neo AST, SMT và hậu kiểm CPython) cùng bộ dữ liệu chuẩn **`behavior_250`** gồm 245 chương trình và 644 khẳng định.
> - **Thứ hai, về kết quả thực nghiệm:** Hệ thống đạt **91,8%** chính xác tổng thể, **99,8%** khi ra quyết định với **0 False Accept**, dẫn đầu ở vòng lặp (91,7%) và phát hiện trọn vẹn **17/17** nhánh không tới được.
> - **Thứ ba, về hướng tiếp theo:** Kết quả khẳng định tính khả thi của hướng kết hợp kiểm soát lỗi dịch với kiểm chứng hình thức; trong 15 tuần Đồ án Tốt nghiệp, nhóm sẽ mở rộng kiểu và miền dữ liệu, bổ sung sinh bất biến vòng lặp và tối ưu chi phí Tầng 1."

### Slide 13 — Trân trọng cảm ơn & Q&A *(11:50 – 12:00)*
> "Phần trình bày của nhóm đến đây là kết thúc. Xin trân trọng cảm ơn Quý Thầy/Cô Hội đồng 8L đã lắng nghe, và nhóm rất mong nhận được câu hỏi cùng đóng góp ý kiến từ Thầy/Cô."

---

## Phần 2: Phân tích Hội đồng 8L & Bộ Câu hỏi Phản biện (Q&A)

### Góc nhìn dự đoán theo chuyên môn của 3 Thầy/Cô trong Hội đồng 8L
- **TS. Diệp Thanh Đăng (Chủ tịch Hội đồng)** — Bộ môn Hệ thống và Mạng máy tính: thường quan tâm đến **kiến trúc hệ thống, hiệu năng/độ trễ, khả năng mở rộng (scalability) và nút thắt cổ chai**.
- **ThS. Dương Đức Tín (Thư ký Hội đồng)** — Bộ môn Khoa học Máy tính: thường hỏi sâu về **thuật toán, tính chặt chẽ thực nghiệm, ground truth, bias của LLM, xử lý vòng lặp và logic hình thức**.
- **ThS. Trần Thị Ngọc Trâm (Ủy viên Hội đồng)** — hướng dẫn môn Công nghệ Phần mềm (`CO3001`): thường quan tâm đến **giá trị ứng dụng trong quy trình phát triển/kiểm thử phần mềm, trải nghiệm với `UNKNOWN`, tính khả thi kế hoạch 15 tuần và đóng góp từng thành viên**.

---

### Nhóm 1 — Hệ thống, Hiệu năng & Khả năng mở rộng *(góc nhìn TS. Diệp Thanh Đăng)*

**1. Tầng 1 gọi 3 LLM lớn (27B–31B+), cộng Z3 và CPython ở Tầng 2 — độ trễ và chi phí ra sao? Có chạy thực tế trong IDE được không?**
- Thừa nhận thẳng đây là hạn chế đã nêu ở Slide 11. Tuy nhiên 3 mô hình Tầng 1 độc lập nên **gọi song song (parallel)**, độ trễ chỉ tính theo mô hình chậm nhất.
- Hiện tại phù hợp hơn cho luồng **CI/CD bất đồng bộ (review PR)** thay vì kiểm tra tức thời khi đang gõ trong IDE.
- Ở ĐATN (15 tuần), nhóm sẽ triển khai **định tuyến thích ứng (adaptive routing)**: câu đơn giản chỉ gọi 1 mô hình nhẹ + kiểm tra cú pháp, chỉ câu phức tạp/mơ hồ mới kích hoạt bỏ phiếu 3 mô hình.

**2. Tại sao miền dữ liệu chỉ giới hạn số nguyên `[-12, 12]`? Mở rộng lên 32-bit, chuỗi, mảng thì có bị bùng nổ trạng thái không?**
- Miền `[-12, 12]` được chọn để: (1) CPython chạy vét cạn tạo **ground truth khách quan tuyệt đối** cho 245 chương trình, và (2) vừa đủ nhỏ để vòng lặp kết thúc rõ ràng mà vẫn phơi bày đủ lỗi logic (chia nguyên, nhánh chết, vòng lặp).
- Khi mở rộng lên số nguyên 32-bit, **Z3 giải theo ký hiệu (symbolic)** nên không bùng nổ theo kích thước miền số nguyên như brute-force; nút thắt thực sự nằm ở **vòng lặp có số lần lặp phụ thuộc đầu vào** và **cấu trúc dữ liệu động (list/dict)** — đây là trọng tâm của kế hoạch 15 tuần.

**3. Kiến trúc 2 tầng có cần thiết không, sao không dùng một LLM mạnh hơn làm thẳng từ đầu đến cuối?**
- Dù LLM mạnh hơn, bản chất vẫn là suy luận xác suất, không tạo ra **bằng chứng toán học** hay **phản ví dụ chắc chắn** và khó đảm bảo *0 False Accept* (ngay cả *LLM judge + trace* vẫn sai 145/644 câu).
- Tách 2 tầng tận dụng đúng thế mạnh: LLM hiểu/dịch ngôn ngữ tự nhiên (Tầng 1), còn AST/Z3/CPython suy luận logic chính xác tuyệt đối (Tầng 2).

---

### Nhóm 2 — Thuật toán, AI, Logic & Thực nghiệm *(góc nhìn ThS. Dương Đức Tín)*

**4. Tại sao bộ dữ liệu là `behavior_250` (250 CT × 3 = 750) mà chỉ chấm 245 CT và 644 khẳng định? 106 câu còn lại đi đâu?**
- Để giữ ground truth hoàn toàn khách quan bằng thực thi CPython trên `[-12, 12]`, có **106 khẳng định** (trên 5 chương trình bị loại hoàn toàn và một phần các chương trình khác) không xác định được nhãn chuẩn rõ ràng trong giới hạn thực thi, nên nhóm loại khỏi tập chấm để tránh làm nhiễu đánh giá cho cả 7 phương pháp.

**5. Có bị bias khi MiniCPM sinh CoT rồi 3 mô hình khác chấm không? Sao ở Ablation (Slide 10), MiniCPM tự chấm đạt 92,2% cao hơn 91,8%?**
- Tách mô hình sinh (`MiniCPM`) khỏi 3 mô hình kiểm nghĩa độc lập (`Qwen3.8`, `DeepSeek-V4`, `Gemma-4`) chính là để **chống thiên lệch tự xác nhận (self-confirmation bias)**.
- Ở Ablation, tự chấm 1 mô hình cao hơn 0,4 đpt (3 câu) vì nó cho qua thêm 8 câu, nhưng **số lỗi sai tăng gấp 6 lần (1 → 6 lỗi, đều là false reject ở loops)**. Giảm 6× lỗi chỉ với 1,24 đpt độ phủ là đánh đổi rất đáng giá.

**6. Vòng lặp xử lý thế nào trong SMT? Tại sao `loops/p0091.py` cần CPython cứu lỗi?**
- Với vòng lặp, bộ kiểm chứng dùng **tóm tắt vòng lặp (loop summary)** kết hợp điều kiện đường đi từ AST. Ở `loops/p0091.py`, tóm tắt bỏ sót nhánh không vào thân vòng lặp (`if y > 0`) nên ban đầu báo `VERIFIED`. Bước **hậu kiểm CPython** chạy thử `(0, 0)` phát hiện vi phạm tại dòng 7 và sửa thành `FALSE`.

**7. Lỗi duy nhất `loops/p0094.py` (`if not A` → `A => False`) bị 2/3 mô hình duyệt nhầm. Nếu chương trình phức tạp hơn thì tỷ lệ lọt cổng Tầng 1 có tăng không?**
- Bỏ phiếu 2/3 giảm mạnh lỗi ngẫu nhiên nhưng chưa chống triệt để **lỗi tương quan (correlated error)** khi nhiều LLM cùng dịch sai cấu trúc logic phủ định/kéo theo.
- Hướng xử lý ở ĐATN: bổ sung **kiểm tra ngữ nghĩa có cấu trúc** (ví dụ đối chiếu bảng chân trị trên mẫu thử nhỏ cho `not`, `=>`) trước khi chuyển sang Tầng 2.

**8. Tại sao `UNREACHABLE` được gán là `FALSE`? Trong logic hình thức, $\forall$ trên tập rỗng (*vacuous truth*) là `TRUE` chứ?**
- Theo logic vị từ thuần túy thì mệnh đề trên tập rỗng là *vacuously true*. Nhưng trong bài toán **kiểm chứng lời giải thích mã nguồn**, việc AI mô tả hành vi tại dòng dead code là **ảo giác gây hiểu nhầm cho lập trình viên**.
- Do đó bài toán yêu cầu dòng `L` phải **tới được (reachable)**; nếu không tới được thì gắn `UNREACHABLE` và quy về `FALSE`. Chính vì không tách bước kiểm tra reachability nên cả 6 baseline đều bị lừa ở `unreachable/p0009.py`.

---

### Nhóm 3 — Công nghệ Phần mềm, Ứng dụng & Kế hoạch ĐATN *(góc nhìn ThS. Trần Thị Ngọc Trâm)*

**9. So với Unit Test, Fuzzing và Static Analysis (Pylint, SonarQube), hệ thống giải quyết thêm được gì?**
- Unit Test/Fuzzing chỉ kiểm tra **input/output** trên một số test case rời rạc; Static Analysis truyền thống chủ yếu bắt lỗi cú pháp/anti-pattern cố định.
- Hệ thống của nhóm kiểm chứng trực tiếp **mệnh đề ngôn ngữ tự nhiên** của AI tại **từng dòng trung gian**, chứng minh trên toàn miền đầu vào và trả về ngay **test case phản ví dụ** để debug.

**10. Hệ thống xử lý `UNKNOWN` (52/644 ≈ 8,1%) như thế nào? Có bị tính ăn gian điểm hay làm giảm tính hữu dụng không?**
- **Về mặt chấm điểm thực nghiệm (chống ăn gian):** Ở chỉ số độ chính xác tổng thể (`91,8% = 591/644`), toàn bộ 52 ca `UNKNOWN` **đều không được tính là đúng**, nên không thể lạm dụng `UNKNOWN` để kéo điểm. Nhóm báo cáo tách bạch cả 3 chỉ số: độ chính xác tổng thể (`91,8%`), độ phủ (`91,9%`) và độ chính xác khi quyết định (`99,8%`).
- **Về mặt nội bộ pipeline:** Không trả `UNKNOWN` chung chung mà gắn rõ điểm dừng — **44 ca dừng ở Tầng 1** (38 rớt cổng bỏ phiếu 2/3, 6 thiếu biểu thức hợp lệ) và **8 ca dừng ở Tầng 2** (vượt giới hạn phân tích vòng lặp/SMT).
- **Về mặt ứng dụng thực tế:** Pipeline chỉ đóng vai trò động cơ kiểm chứng lõi cung cấp nhãn + lý do dừng; còn chính sách xử lý tiếp theo tùy thuộc lớp ứng dụng — ví dụ chặn PR yêu cầu review thủ công (ngữ cảnh an toàn cao), yêu cầu AI diễn đạt lại câu giải thích (nếu dừng Tầng 1), hoặc chạy thêm fuzzing/test động trên CPython (nếu dừng Tầng 2).

**11. Kế hoạch 15 tuần (Slide 11) làm cả mở rộng miền, loop invariant và tối ưu Tầng 1 — có quá tham vọng không?**
- Ba hướng được thiết kế **module độc lập** để 3 thành viên triển khai song song theo biểu đồ Gantt:
  - Thành viên 1: Tầng 1 (định tuyến thích ứng + kiểm tra bảng chân trị chống lỗi dịch).
  - Thành viên 2: Tầng 2 (sinh bất biến vòng lặp + mở rộng kiểu dữ liệu).
  - Thành viên 3: Benchmark mở rộng + đánh giá/tích hợp.
- Ưu tiên bắt buộc (*must-have*): mở rộng kiểu dữ liệu + tối ưu Tầng 1; *loop invariant* làm theo từng cấp độ từ vòng lặp đơn đến vòng lặp lồng nhau.

**12. Đóng góp cụ thể của từng thành viên trong nhóm 3 người là gì?**
- *(Điền đúng tên Tâm / Công / Dũng trước buổi bảo vệ theo 3 mảng: Tầng 1 cổng ngữ nghĩa, Tầng 2 AST/SMT/CPython, và bộ dữ liệu `behavior_250` + thực nghiệm 6 baselines/ablation).*
