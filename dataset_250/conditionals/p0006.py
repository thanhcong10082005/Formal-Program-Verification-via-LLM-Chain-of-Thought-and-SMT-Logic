def clover_triple3(_initial_x):
    x = _initial_x
    if x == 0:
        r = 0
    else:
        y = 2 * x
        r = x + y
    assert r == 3 * x
