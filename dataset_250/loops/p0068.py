def main(_initial_m: int, _initial_a: int):
    m = _initial_m
    a = _initial_a
    j = 0
    k = 0
    while k < 1:
        if m < a:
            m = a
        k = k + 1
    assert a <= m
