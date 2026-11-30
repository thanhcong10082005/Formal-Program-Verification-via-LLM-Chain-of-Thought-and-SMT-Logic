def main(_initial_n: int):
    n = _initial_n
    x = 0
    while x < n:
        x = x + 1
    if n >= 0:
        assert x == n
