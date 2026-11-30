def main(_initial_bound_1: int):
    bound_1 = _initial_bound_1
    sn = 0
    x = 0
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        x = x + 1
        sn = sn + 1
    if sn != -1:
        assert sn == x
