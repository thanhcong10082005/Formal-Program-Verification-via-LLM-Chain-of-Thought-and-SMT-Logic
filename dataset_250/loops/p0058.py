def main(_initial_y: int):
    y = _initial_y
    x = 1
    while x <= 100:
        y = 100 - x
        x = x + 1
    assert y < 100
