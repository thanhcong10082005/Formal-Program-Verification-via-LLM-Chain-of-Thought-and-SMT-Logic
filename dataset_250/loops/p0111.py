def main(_initial_x: int, _initial_n: int):
    x = _initial_x
    n = _initial_n
    if not (_initial_x == 0 and n > 0):
        return
    while x <= n:
        x = x + 1
    assert x == n
