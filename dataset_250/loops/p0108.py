def main(_initial_N: int):
    N = _initial_N
    x = 1
    while x < N:
        x = x + 2
    assert not x % 2 != 0
