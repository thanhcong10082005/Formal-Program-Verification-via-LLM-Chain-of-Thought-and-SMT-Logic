def quadrant_axis_bug(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    if x >= 0 and y >= 0:
        q = 1
    elif x < 0 and y >= 0:
        q = 2
    elif x < 0 and y < 0:
        q = 3
    else:
        q = 4
    assert not (x == 0 or y == 0) or q == 0
