def dog_years(_initial_h):
    h = _initial_h
    d = 7 * h
    if h >= 0:
        assert d == 7 * h and d >= h
