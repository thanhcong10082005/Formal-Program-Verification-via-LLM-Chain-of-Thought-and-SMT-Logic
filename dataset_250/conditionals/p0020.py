def signum_fn(_initial_x):
    x = _initial_x
    if x > 0:
        s = 1
    elif x < 0:
        s = -1
    else:
        s = 0
    assert (x > 0 and s == 1) or (x < 0 and s == -1) or (x == 0 and s == 0)
