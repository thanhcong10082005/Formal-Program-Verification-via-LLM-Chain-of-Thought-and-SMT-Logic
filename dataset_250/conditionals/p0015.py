def mbpp_count_equal_three(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if a == b and b == c:
        cnt = 3
    elif a == b or b == c or a == c:
        cnt = 2
    else:
        cnt = 1
    assert (cnt == 1 or cnt == 2 or cnt == 3) and ((cnt == 3) == (a == b and b == c))
