def main(_initial_nd_1: int, _initial_LARGE_INT: int):
    nd_1 = _initial_nd_1
    LARGE_INT = _initial_LARGE_INT
    x = -50
    y = nd_1
    if not (-1000 < y and y < LARGE_INT):
        return
    while x < 0:
        x = x + y
        y = y + 1
    assert y > 0
