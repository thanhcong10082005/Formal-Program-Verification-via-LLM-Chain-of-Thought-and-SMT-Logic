def main(_initial_N: int):
    N = _initial_N
    x = 0
    while x < N:
        x = x + 2
    assert x % 2 != 0
