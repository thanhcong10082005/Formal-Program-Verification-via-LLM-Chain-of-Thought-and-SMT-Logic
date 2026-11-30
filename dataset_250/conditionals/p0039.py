def bounded_increment_bug(_initial_x, _initial_cap):
    x = _initial_x
    cap = _initial_cap
    if x < cap:
        nx = x + 2
    else:
        nx = cap
    if x <= cap:
        assert nx <= cap
