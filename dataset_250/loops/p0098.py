def main(_initial_bound_1: int):
    bound_1 = _initial_bound_1
    x = 1
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        x = x + 4
    assert not x % 4 != 0
