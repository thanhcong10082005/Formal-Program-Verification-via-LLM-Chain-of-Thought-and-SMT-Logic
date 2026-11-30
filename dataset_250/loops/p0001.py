def main(_initial_k: int, _initial_i: int, _initial_bound_1: int):
    k = _initial_k
    i = _initial_i
    bound_1 = _initial_bound_1
    if not (0 <= _initial_k and _initial_k <= 1 and (_initial_i == 1)):
        return
    step_1 = 0
    while step_1 < bound_1:
        step_1 = step_1 + 1
        i = i + 1
        k = k - 1
    assert 1 <= i + k and i + k <= 2 and (i >= 1)
