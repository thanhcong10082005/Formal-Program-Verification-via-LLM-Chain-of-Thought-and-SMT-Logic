def main(_initial_n: int):
    n = _initial_n
    x = n
    while x > 1:
        x = x - 1
    if x != 1:
        assert n < 0
