def main(_initial_bound_1: int, _initial_nd_1: int):
    bound_1 = _initial_bound_1
    nd_1 = _initial_nd_1
    c = 0
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if nd_1 != 0:
            if c != 40:
                c = c + 1
        elif c == 40:
            c = 1
    if c != 40:
        assert c <= 40
