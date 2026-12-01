# Bản lưu benchmark cũ

- [Dataset 1.000 chương trình](../dataset/) và [bảng tổng hợp 200 mẫu](benchmark_200.csv).
- [Các lượt chạy cũ](legacy_runs.tar.gz) gồm checkpoint, log, ca kiểm thử và kết quả đối chiếu nhãn. Gói giữ các đường dẫn ban đầu dưới `results/`.

Chạy `tar -xzf results/legacy_runs.tar.gz` từ thư mục gốc của một bản checkout nhánh lưu trữ để giải nén. Các giá trị xác thực đã được che trong gói. Tệp PID, khóa chạy và cache bytecode được loại khỏi gói.
