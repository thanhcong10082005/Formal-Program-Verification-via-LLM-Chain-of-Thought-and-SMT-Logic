def main(_initial_n: int, _initial_nd_1: int):
    n = _initial_n
    nd_1 = _initial_nd_1
    x = 1
    m = 1
    while x < n:
        if nd_1 != 0:
            m = x
        x = x + 1
    if n > 1:
        assert m >= 1
