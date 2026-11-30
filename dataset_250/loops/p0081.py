def main(_initial_a: int, _initial_m: int, _initial_j: int):
    a = _initial_a
    m = _initial_m
    j = _initial_j
    if not a <= _initial_m:
        return
    if not j < 1:
        return
    k = 0
    while k < 1:
        if m < a:
            m = a
        k = k + 1
    assert a >= m
