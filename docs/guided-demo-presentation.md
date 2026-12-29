# Trình bày demo theo giai đoạn

## Cách sử dụng

1. Mở mẫu “Điều kiện rẽ nhánh”. Mặc định là **Trình bày từng bước**, giai đoạn 1/5, một câu, chưa có verdict hay witness.
2. Chọn **Phát biểu 2**, bấm **Tiếp** tới Biểu thức và điểm neo, rồi Kiểm chứng. Hồ sơ cũ ghi thiếu lịch sử Q1/Q2 thay vì dựng lại.
3. Bấm Tiếp tới Bằng chứng. Dùng **Dòng trước / Phát trace / Dòng tiếp** để xem các frame; bảng biến và con trỏ cùng một thời điểm trước dòng. Phát trace dừng tại frame cuối, không tự công bố verdict.
4. Bấm **Tiếp** chính để tới Kết luận. Chọn claim khác sẽ quay về giai đoạn đầu và xóa bằng chứng đang hiển thị.
5. **Xem toàn bộ kết quả** cho phép tra cứu mọi claim đã nhận. **Trở về trình bày từng bước** đưa claim đang chọn về giai đoạn đầu.
6. Chi tiết kỹ thuật và Nhật ký đầy đủ thu gọn mặc định, mở ra theo chiều dài trang. Trong chế độ trình bày, nhật ký chỉ hiện sự kiện của claim đang xem tới giai đoạn đã mở; chế độ kết quả mới cho xem mọi sự kiện.

Nút ▶ cạnh chế độ phân tích tạo request thật. Nút **Phát các bước** chỉ chuyển giai đoạn theo dữ liệu đã có, dừng ở Bằng chứng; nút **Phát trace** chỉ chuyển frame. Các thao tác xem lại không gọi API.

## Kiến trúc và giới hạn

`timeline.js` giữ hợp đồng NDJSON/khử trùng. `presentation.js` lập mô hình theo claim, query được khóa bằng attempt/path/stage; bắt đầu/kết thúc cập nhật cùng một truy vấn. Các đường hoặc lần dịch khác nhau không bị gộp thành một kết quả solver.

`app.js` giữ riêng `state.step`, `state.selected` và `state.frame`. Nhận result chỉ cập nhật dữ liệu, không chọn bước/claim hoặc tự chuyển sang tổng kết. Đổi mẫu trong lúc live chạy giữ khóa request tới khi lượt cũ xong, bỏ dữ liệu trả muộn.

Không sửa thuật toán verifier, schema dữ liệu hay miền/allowlist hiện có. Hồ sơ thiếu lịch sử, trace chưa xác nhận, không khả đạt, chưa kết luận và prover vòng lặp đều giữ nguyên giới hạn bằng chứng. Không tạo trạng thái giả để đủ năm giai đoạn.

## Kiểm thử

Chạy `node --test tests/web/*.test.cjs` với jsdom như `tests/web/README.md`: 19 ca, không skip. Backend/endpoint: `python -m pytest tests/pipeline/test_verification_timeline.py -q`.

Chỉ deploy Preview từ nhánh `feature/guided-demo-presentation`; nhóm duyệt trước khi merge main/promote Production. Chưa sửa slide, báo cáo hoặc lời thoại theo tương tác mới.
