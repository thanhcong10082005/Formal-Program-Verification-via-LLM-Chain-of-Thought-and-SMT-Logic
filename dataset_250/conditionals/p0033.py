def max_of_three_elif_bug(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    m = a
    if b > m:
        m = b
    elif c > m:
        m = c
    assert m >= a and m >= b and m >= c
