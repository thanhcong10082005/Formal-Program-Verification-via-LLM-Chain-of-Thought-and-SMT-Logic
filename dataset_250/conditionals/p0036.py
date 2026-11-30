def triangle_check_bug(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if a + b > c and b + c > a:
        valid = 1
    else:
        valid = 0
    if a > 0 and b > 0 and c > 0:
        assert not (valid == 1) or a + c > b
