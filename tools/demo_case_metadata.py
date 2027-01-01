"""Reviewed display metadata. The English sentences remain benchmark inputs."""

CASES = [
    ("loop_modulo_branches", "loops/p0102.py", True, "2", "Nhiều nhánh và phép chia dư", "Branches and remainders",
     "Theo dõi x và y qua nhiều nhánh trong vòng lặp.", "Follow x and y through branching loop updates.", ["x", "y", "step_1"], [
         "Trước mỗi lần chạy dòng 7, step_1 nhỏ hơn hoặc bằng bound_1.",
         "Trước mỗi lần chạy dòng 9, nếu x chia 3 dư 1 thì y bằng 0.",
         "Trước mỗi lần chạy dòng 21, y bằng 0 hoặc bằng 1."]),
    ("loop_delayed_error", "loops/p0037.py", True, "2", "Sai lệch sau nhiều vòng", "An error after several iterations",
     "Nhận xét sai có thể chỉ lộ ra sau nhiều vòng cập nhật.", "A false claim may emerge only after repeated updates.", ["c", "nd_1", "step_1"], [
         "Trước mỗi lần chạy dòng 6, step_1 nhỏ hơn hoặc bằng bound_1.",
         "Trước mỗi lần chạy dòng 9, nếu c bằng 4 thì nd_1 bằng 0.",
         "Trước mỗi lần chạy dòng 13, c nhỏ hơn hoặc bằng 4."]),
    ("loop_synchronized", "loops/p0012.py", True, "2", "Các biến cập nhật đồng bộ", "Synchronized variables",
     "Kiểm tra quan hệ giữa các biến qua hai hướng cập nhật.", "Check variable relations across two update branches.", ["w", "x", "nd_1"], [
         "Trước mỗi lần chạy dòng 9, step_1 nhỏ hơn hoặc bằng bound_1.",
         "Trước mỗi lần chạy dòng 11, nếu nd_1 bằng 0 thì w bằng x.",
         "Trước mỗi lần chạy dòng 15, y nhỏ hơn hoặc bằng _initial_y."]),
    ("loop_update_order", "loops/p0050.py", False, "2", "Trước hay sau phép gán?", "Before or after an assignment?",
     "Phân biệt giá trị trước dòng mã và sau khi cập nhật.", "Distinguish before-line values from updated values.", ["x", "_initial_x", "step_1"], [
         "Trước mỗi lần chạy dòng 14, step_1 nhỏ hơn bound_1.",
         "Trước mỗi lần chạy dòng 16, x bằng _initial_x cộng 10 nhân step_1.",
         "Trước mỗi lần chạy dòng 18, nếu y bằng 0 thì _initial_y bằng 0."]),
    ("loop_counter", "loops/p0078.py", False, "3", "Bộ đếm và điều kiện", "A counter and its conditions",
     "Đối chiếu quan hệ c và n sau các nhánh cập nhật.", "Check c and n after conditional updates.", ["c", "n", "step_1"], [
         "Trước mỗi lần chạy dòng 9, step_1 không âm.",
         "Trước mỗi lần chạy dòng 12, nếu nd_1 bằng 0 thì c bằng n.",
         "Trước mỗi lần chạy dòng 16, nếu c bằng n thì n nhỏ hơn hoặc bằng −1."]),
    ("loop_guarded_count", "loops/p0035.py", False, "2", "Tăng có điều kiện", "Conditional increments",
     "Kiểm tra giới hạn của bộ đếm qua vòng lặp.", "Check a counter bound across loop iterations.", ["i", "y", "step_1"], [
         "Trước mỗi lần chạy dòng 13, step_1 nhỏ hơn hoặc bằng bound_1.",
         "Trước mỗi lần chạy dòng 15, i nhỏ hơn hoặc bằng y.",
         "Trước mỗi lần chạy dòng 18, nếu i nhỏ hơn y thì i lớn hơn hoặc bằng 0."]),
    ("basic_branch", "unreachable/p0020.py", False, "2", "Điều kiện rẽ nhánh", "Branch conditions",
     "Ví dụ cơ bản về nhận xét sai và dòng không khả đạt.", "A basic example of a false claim and an unreachable line.", ["x", "_initial_x"], [
         "Trước mỗi lần chạy dòng 3, nếu 3 nhân x lớn hơn 3 thì 3 nhân x không nhỏ hơn 6.",
         "Trước mỗi lần chạy dòng 3, x khác 1.",
         "Trước mỗi lần chạy dòng 4, x bằng 0."]),
    ("basic_loop", "loops/p0120.py", False, "1", "Vòng lặp nhân đôi", "A doubling loop",
     "Ví dụ cơ bản về giá trị trong vòng lặp.", "A basic example of values inside a loop.", ["x", "y"], [
         "Trước mỗi lần chạy dòng 4, x nhỏ hơn hoặc bằng y.",
         "Trước mỗi lần chạy dòng 5, x dương.",
         "Trước mỗi lần chạy dòng 6, nếu x nhỏ hơn y thì vòng lặp tiếp tục."]),
    ("basic_division", "arithmetic/p0029.py", False, "3", "Phép chia nguyên", "Integer division",
     "Ví dụ cơ bản về phép chia sàn và số lẻ.", "A basic example of floor division and odd integers.", ["x", "r"], [
         "Trước mỗi lần chạy dòng 3, x bằng _initial_x.",
         "Trước mỗi lần chạy dòng 4, nếu x lớn hơn 0 thì phát biểu r bằng 3 nhân x là sai vì assert thất bại với x lẻ, nhưng cụ thể r bằng 7 nhân x chia sàn cho 2.",
         "Trước mỗi lần chạy dòng 5, nếu x dương thì r khác 3 nhân x khi x lẻ."]),
]
