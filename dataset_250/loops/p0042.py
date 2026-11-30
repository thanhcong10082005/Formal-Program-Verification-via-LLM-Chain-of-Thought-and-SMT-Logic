def main(_initial_n: int, _initial_nd_1: int):
    n = _initial_n
    nd_1 = _initial_nd_1
    x = 0
    m = 0
    while x < n:
        if nd_1 != 0:
            m = x
        x = x + 1
    if n > 0:
        assert m >= 0
