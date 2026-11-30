def swap_arithmetic(_initial_x, _initial_y):
    x0 = _initial_x
    y0 = _initial_y
    x = x0
    y = y0
    x = y - x
    y = y - x
    x = y + x
    assert x == y0 and y == x0
