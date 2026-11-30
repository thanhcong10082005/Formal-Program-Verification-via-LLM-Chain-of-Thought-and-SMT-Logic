def main(_initial_y: int):
    y = _initial_y
    x = 1
    while x < y:
        x = x + x
    assert x >= 1
