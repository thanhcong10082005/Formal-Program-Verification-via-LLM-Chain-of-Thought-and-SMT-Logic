def main(_initial_w: int, _initial_y: int, _initial_bound_1: int, _initial_nd_1: int):
    w = _initial_w
    y = _initial_y
    bound_1 = _initial_bound_1
    nd_1 = _initial_nd_1
    x = w
    z = y
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if nd_1 != 0:
            w = w + 1
            x = x + 1
        else:
            y = y - 1
            z = z - 1
    assert w == x and y == z
