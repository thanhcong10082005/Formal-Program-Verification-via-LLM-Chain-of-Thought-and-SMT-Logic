def main(_initial_n: int):
    n = _initial_n
    x = n
    while x >= 0:
        x = x - 1
    if n >= 0:
        assert x == 0
