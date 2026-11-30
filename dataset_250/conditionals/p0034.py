def signum_zero_bug(_initial_x):
    x = _initial_x
    if x >= 0:
        s = 1
    else:
        s = -1
    assert (x > 0 and s == 1) or (x < 0 and s == -1) or (x == 0 and s == 0)
