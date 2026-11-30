def multiple_returns(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    more = x + y
    less = x - y
    assert more + less == 2 * x and more - less == 2 * y
