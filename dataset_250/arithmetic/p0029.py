def triple_half_bug(_initial_x):
    x = _initial_x
    r = (7 * x) // 2
    if x > 0:
        assert r == 3 * x
