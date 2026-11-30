def mbpp_min_of_three(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if a <= b and a <= c:
        m = a
    elif b <= a and b <= c:
        m = b
    else:
        m = c
    assert m <= a and m <= b and m <= c and (m == a or m == b or m == c)
