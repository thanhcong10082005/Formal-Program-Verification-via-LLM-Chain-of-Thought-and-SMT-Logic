def main(_initial_y: int, _initial_x: int, _initial_z: int, _initial_bound_1: int):
    y = _initial_y
    x = _initial_x
    z = _initial_z
    bound_1 = _initial_bound_1
    if not (_initial_y > 0 or _initial_x > 0 or _initial_z > 0):
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        if x > 0:
            x = x + 1
        if y > 0:
            y = y + 1
        else:
            z = z + 1
    assert x > 0 or y > 0 or z > 0
