def clover_abs_bug(_initial_x):
    x = _initial_x
    if x <= 0:
        y = -x
    else:
        y = x
    assert y > 0
