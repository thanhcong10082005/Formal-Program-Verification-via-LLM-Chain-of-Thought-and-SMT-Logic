def mbpp_count_equal_three_bug(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    cnt = 1
    if a == b:
        cnt = cnt + 1
    if b == c:
        cnt = cnt + 1
    if a == c:
        cnt = cnt + 1
    assert cnt <= 3
