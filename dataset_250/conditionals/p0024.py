def clover_triple3_bug(_initial_x):
    x = _initial_x
    if x <= 1:
        r = 0
    else:
        r = 3 * x
    assert r == 3 * x
