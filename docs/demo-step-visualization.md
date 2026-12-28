# Demo từng bước — hướng dẫn nghiệm thu Preview

## Phạm vi

Giữ frontend HTML/CSS/JavaScript, API và danh sách mã nguồn được phép của bản Vercel. Bổ sung nhật ký sự kiện phiên bản 1, quan sát truy vấn thật, trace CPython có giới hạn và bộ điều khiển xem lại ở phía trình duyệt.

- `schema_version`, `run_id`, `seq` nhận diện/khử trùng sự kiện. `claim_id`, `path_id`, `attempt` phân biệt phát biểu, đường đi, lần dịch. `elapsed_ms` là thời gian từ khi bắt đầu lượt; thời gian riêng truy vấn ở `data.duration_ms`.
- Callback core tùy chọn, lỗi observer không thay đổi verdict. Q1/Q2 được ghi trước/sau lời gọi thật; Q2 bị bỏ qua trên đường Q1 UNSAT. Nhánh bất biến/prover vòng lặp có nhãn riêng, không dựng kết quả Q1/Q2 cho nhánh này.
- `backend_result` là kết quả trước kiểm tra cụ thể bổ sung. `claim_final` là kết luận sau cùng và có thể khác kết quả backend. UNKNOWN hoặc không tìm thấy vi phạm trong vài đầu vào không được trình bày thành chứng minh.
- Hồ sơ đã lưu không có lịch sử LLM/Z3 gốc: giao diện ghi rõ phần này. Trace của hồ sơ là lượt tái chạy CPython hiện tại từ witness đã lưu. Web dùng judge đơn; số liệu bỏ phiếu 2/3 trong báo cáo là cấu hình khác.
- Trace chỉ gồm `before_line`, biến nguyên/Boolean, tối đa 150 frame và 128 KiB dữ liệu frame cho một lượt. Chỉ phát chuỗi liên tục tới điểm neo khi trạng thái và kết quả vị từ khớp phản ví dụ; nếu không khớp hoặc vượt giới hạn thì giữ bằng chứng cuối và thông báo thiếu trace. Không nối tiền tố bị cắt với trạng thái cuối.
- Dừng/Phát/Tiếp/Trước không tạo request phân tích. Dừng chỉ tác động trình bày; NDJSON và worker vẫn tiếp tục. Khóa phân tích hiện chỉ áp dụng trong một tiến trình, chưa phải giới hạn toàn bộ instance Vercel.

## Kịch bản diễn tập khoảng 4 phút

1. **0:00–0:30:** mở mẫu “Điều kiện rẽ nhánh”. Chỉ mã đầu vào, miền [-12, 12] và nguồn “Hồ sơ đã lưu”. Nêu: “Đầu ra là kết luận cho từng phát biểu kèm điểm neo và bằng chứng có thể xem lại.”
2. **0:30–1:45:** bấm **Về đầu**, dùng **Tiếp** qua câu, biểu thức và neo. Tại sự kiện trace bấm **Phát**, tốc độ 1× hoặc 0,5×. Dừng ở dòng vi phạm để chỉ bảng biến và giá trị hai vế. Nêu: “Đây là trạng thái trước dòng tô sáng. Với đầu vào phản ví dụ, phép so sánh này sai; Python đã tái hiện vi phạm.” Có thể mở nhật ký để nhảy tới đúng frame.
3. **1:45–2:30:** bấm **Về kết quả**, chọn phát biểu không khả đạt. Nêu: “Điểm neo này không thể tới được trong mô hình và miền đang xét, nên không có trace thực thi đi tới nó. Hồ sơ cũ thiếu lịch sử truy vấn gốc, hệ thống không dựng lại các kết quả SAT/UNSAT.”
4. **2:30–3:35:** chọn **LLM + Z3**, bấm ▶. Quan sát trạng thái thật, câu LLM, đối chiếu, neo, Q1/Q2 và kết luận. Có thể dừng trình bày trong lúc máy chủ tiếp tục chạy. Nêu cấu hình judge đơn. Nếu chờ quá 30–40 giây, dùng **Mở kết quả đã lưu** hoặc chọn mẫu khác và chỉ rõ nguồn dự phòng. Lượt cũ vẫn chạy, dữ liệu trả muộn không ghi đè hồ sơ đang xem; nút phân tích tạm khóa tới khi lượt cũ kết thúc để tránh phát sinh thêm request.
5. **3:35–4:00:** **Về kết quả**, chọn một phát biểu và kết lại bằng đầu vào–vị trí kiểm tra–bằng chứng–kết luận. Không cần mở thêm mẫu vòng lặp nếu thiếu thời gian.

## Kiểm thử

```powershell
python -m pytest tests/pipeline tests/baselines -q
node --test tests/web/timeline.test.cjs
# Cách chạy toàn bộ 10 test frontend: tests/web/README.md
python report/reproduce.py
```

Backend kiểm tra observer không đổi verdict, Q2 bỏ qua, trace khớp/không khớp, trace bị cắt, dữ liệu mẫu, LLM giả qua pipeline thật, thay đổi verdict do concrete search và HTTP/NDJSON. Frontend kiểm tra tua lùi, định danh chuỗi, khử trùng/sự kiện cũ, chia chunk UTF-8, EOF không newline, stream lỗi, DOM ổn định và dừng trong lúc stream vẫn nhận kết quả.

Chỉ deploy **Preview** trên nhánh `feature/demo-step-visualization`. Chờ nhóm duyệt trước khi merge/promote Production. Video dự phòng nên quay từ giao diện Preview sau khi nhóm chốt cách trình bày, theo kịch bản trên.
