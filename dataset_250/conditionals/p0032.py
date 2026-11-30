def clamp_inverted_bounds_bug(_initial_x, _initial_lo, _initial_hi):
    x = _initial_x
    lo = _initial_lo
    hi = _initial_hi
    if x < lo:
        r = lo
    elif x > hi:
        r = hi
    else:
        r = x
    assert lo <= r and r <= hi
