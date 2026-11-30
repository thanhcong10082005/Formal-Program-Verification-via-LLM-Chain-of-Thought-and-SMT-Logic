def main(_initial_n: int, _initial_bound_1: int, _initial_nd_1: int):
    n = _initial_n
    bound_1 = _initial_bound_1
    nd_1 = _initial_nd_1
    c = 0
    if not n > 0:
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if nd_1 != 0:
            if c != n:
                c = c + 1
        elif c == n:
            c = 1
    if c == n:
        assert n <= -1
