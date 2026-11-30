def double_quadruple_bug(_initial_x):
    x = _initial_x
    a = 2 * x
    b = a + 2
    assert b == 4 * x
