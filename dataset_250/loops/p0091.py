def main(_initial_y: int, _initial_x: int):
    y = _initial_y
    x = _initial_x
    if y > 0:
        while x < 100:
            x = x + y
    assert y <= 0 or (y < 0 and x >= 100)
