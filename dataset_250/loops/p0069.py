def main(_initial_n: int, _initial_bound_1: int):
    n = _initial_n
    bound_1 = _initial_bound_1
    c = 0
    if not n > 0:
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if c == n:
            c = 1
        else:
            c = c + 1
    if c == n:
        assert c <= n
