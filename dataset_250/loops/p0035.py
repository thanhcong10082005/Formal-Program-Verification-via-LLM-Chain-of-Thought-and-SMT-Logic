def main(_initial_x: int, _initial_y: int, _initial_bound_1: int):
    x = _initial_x
    y = _initial_y
    bound_1 = _initial_bound_1
    i = 0
    if not x >= 0:
        return
    if not y >= 0:
        return
    if not x >= y:
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if i < y:
            i = i + 1
    if i < y:
        assert 0 <= i
