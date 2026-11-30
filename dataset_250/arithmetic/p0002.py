def any_int(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    ok = 1 if (a == b + c or b == a + c or c == a + b) else 0
    assert (ok == 1) == (a == b + c or b == a + c or c == a + b)
