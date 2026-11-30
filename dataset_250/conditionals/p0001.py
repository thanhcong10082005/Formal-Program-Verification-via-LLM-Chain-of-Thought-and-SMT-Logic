def clover_abs(_initial_x):
    x = _initial_x
    if x < 0:
        y = -x
    else:
        y = x
    assert y >= 0 and (y == x or y == -x)
