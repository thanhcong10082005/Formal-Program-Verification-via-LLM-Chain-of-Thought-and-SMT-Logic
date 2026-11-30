def main(_initial_n: int, _initial_nd_1: int):
    n = _initial_n
    nd_1 = _initial_nd_1
    if not n >= 0:
        return
    i = 0
    x = 0
    y = 0
    while i < n:
        i = i + 1
        if nd_1 != 0:
            x = x + 1
            y = y + 2
    else:
        x = x + 2
        y = y + 1
    assert 3 * n == x + y
