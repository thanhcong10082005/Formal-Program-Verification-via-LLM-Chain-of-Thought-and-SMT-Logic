def main(_initial_x: int, _initial_y: int, _initial_z: int, _initial_bound_1: int):
    x = _initial_x
    y = _initial_y
    z = _initial_z
    bound_1 = _initial_bound_1
    if not (_initial_x == _initial_y and _initial_y == 0 and (_initial_z == 0)):
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        x = x + 1
        y = y + 1
        z = z - 2
    assert x == y and x >= 0 and (x + y + z == 0)
