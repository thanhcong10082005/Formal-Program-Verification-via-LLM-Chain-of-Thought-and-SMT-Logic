def clover_min2(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    if x < y:
        z = x
    else:
        z = y
    assert z <= x and z <= y and (z == x or z == y)
