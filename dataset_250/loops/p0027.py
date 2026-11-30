def main(_initial_w: int, _initial_bound_1: int):
    w = _initial_w
    bound_1 = _initial_bound_1
    x = w
    y = w + 1
    z = x + 1
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        y = y + 1
        z = z + 1
    assert y == z
