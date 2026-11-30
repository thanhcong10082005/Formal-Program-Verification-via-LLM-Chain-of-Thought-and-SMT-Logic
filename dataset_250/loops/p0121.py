def main(_initial_y: int):
    y = _initial_y
    x = 0
    while x < y:
        x = x + x
    assert x >= 1
