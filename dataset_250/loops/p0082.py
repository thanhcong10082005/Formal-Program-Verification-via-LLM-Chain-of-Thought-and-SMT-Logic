def main(_initial_y: int):
    y = _initial_y
    x = 0
    while x < 99:
        if y % 2 == 0:
            x = x + 1
        else:
            x = x + 2
    assert x % 2 == y % 2
