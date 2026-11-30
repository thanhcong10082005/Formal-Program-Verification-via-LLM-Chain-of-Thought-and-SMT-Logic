def main(_initial_bound_1: int, _initial_x: int, _initial_nd_1: int):
    bound_1 = _initial_bound_1
    x = _initial_x
    nd_1 = _initial_nd_1
    y = 0
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if x % 3 == 1:
            x = x + 2
            y = 0
        elif x % 3 == 2:
            x = x + 1
            y = 0
        elif nd_1 != 0:
            x = x + 4
            y = 1
        else:
            x = x + 5
            y = 1
    if y == 0:
        assert x % 3 == 0
