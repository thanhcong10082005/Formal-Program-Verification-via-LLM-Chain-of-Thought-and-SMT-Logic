def main(_initial_k: int, _initial_x: int, _initial_y: int, _initial_bound_1: int, _initial_i: int):
    k = _initial_k
    x = _initial_x
    y = _initial_y
    bound_1 = _initial_bound_1
    i = _initial_i
    j = 0
    if not _initial_x + _initial_y == k:
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if j == i:
            x = x + 1
            y = y - 1
        else:
            y = y + 1
            x = x - 1
        j = j + 1
    assert x + y == k
