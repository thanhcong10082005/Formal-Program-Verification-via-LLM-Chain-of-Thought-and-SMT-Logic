def main(_initial_n: int):
    n = _initial_n
    if not n >= 0:
        return
    x = n
    y = 0
    while x > 0:
        y = y + 1
        x = x - 1
    assert n == x + y
