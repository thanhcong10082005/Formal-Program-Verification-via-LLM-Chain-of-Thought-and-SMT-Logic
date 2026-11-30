def main(_initial_x: int, _initial_y: int, _initial_bound_1: int):
    x = _initial_x
    y = _initial_y
    bound_1 = _initial_bound_1
    if not (_initial_x == 1 and _initial_y == 1):
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        x = x + y
        y = x
    assert y >= 1
