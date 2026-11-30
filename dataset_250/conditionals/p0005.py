def clover_triple2(_initial_x):
    x = _initial_x
    if x < 18:
        a = 2 * x
        b = 4 * x
        r = (a + b) // 2
    else:
        y = 2 * x
        r = x + y
    assert r == 3 * x
