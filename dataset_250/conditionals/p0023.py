def clover_triple2_bug(_initial_x):
    x = _initial_x
    if x < 18:
        a = 2 * x
        b = 4 * x + 2
        r = (a + b) // 2
    else:
        r = 3 * x
    assert r == 3 * x
