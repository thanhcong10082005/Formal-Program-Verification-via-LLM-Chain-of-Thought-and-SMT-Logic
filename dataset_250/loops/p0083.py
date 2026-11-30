def main(_initial_x: int):
    x = _initial_x
    y = x + 1
    while x < 1024:
        x = x + 1
        y = y + 1
    assert x == y
