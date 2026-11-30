def manhattan_2d(_initial_x1, _initial_y1, _initial_x2, _initial_y2):
    x1 = _initial_x1
    y1 = _initial_y1
    x2 = _initial_x2
    y2 = _initial_y2
    if x1 >= x2:
        dx = x1 - x2
    else:
        dx = x2 - x1
    if y1 >= y2:
        dy = y1 - y2
    else:
        dy = y2 - y1
    d = dx + dy
    assert d >= 0 and d >= dx and d >= dy
