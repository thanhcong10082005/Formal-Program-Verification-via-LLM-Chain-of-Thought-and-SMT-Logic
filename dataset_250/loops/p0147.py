def main(_initial_a: int, _initial_m: int, _initial_c: int):
    a = _initial_a
    m = _initial_m
    c = _initial_c
    if not a <= _initial_m:
        return
    j = 0
    k = 0
    while k < c:
        if m < a:
            m = a
        k = k + 1
    assert a < m
