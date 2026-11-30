def multiple_returns_bug(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    more = x + y
    less = y - x
    assert more + less == 2 * x
