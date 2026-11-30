def main(_initial_x: int, _initial_y: int, _initial_bound_1: int):
    x = _initial_x
    y = _initial_y
    bound_1 = _initial_bound_1
    if not (_initial_x == _initial_y and _initial_y == 0):
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        x = x + 4
        y = y + 1
    assert x == 4 * y and x >= 0
