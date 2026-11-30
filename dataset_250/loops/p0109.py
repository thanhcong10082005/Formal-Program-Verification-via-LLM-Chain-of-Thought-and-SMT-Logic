def main(_initial_x: int):
    x = _initial_x
    y = x
    while x < 1024:
        x = x + 2
        y = y + 1
    assert x == y
