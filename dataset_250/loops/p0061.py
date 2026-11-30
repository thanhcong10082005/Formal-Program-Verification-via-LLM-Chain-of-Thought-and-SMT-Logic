def main(_initial_y: int, _initial_bound_1: int):
    y = _initial_y
    bound_1 = _initial_bound_1
    c = 0
    if not y >= 0:
        return
    if not y >= 127:
        return
    z = 36 * y
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if c < 36:
            z = z + 1
            c = c + 1
    if c < 36:
        assert z >= 0
