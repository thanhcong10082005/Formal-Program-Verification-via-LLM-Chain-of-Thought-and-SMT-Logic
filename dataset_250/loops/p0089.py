def main(_initial_n: int):
    n = _initial_n
    x = n
    y = 0
    while x > 0:
        x = x - 1
        y = y + 1
    assert y != n
