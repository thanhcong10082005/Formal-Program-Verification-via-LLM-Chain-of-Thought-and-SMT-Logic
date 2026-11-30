def main(_initial_x: int, _initial_y: int):
    x = _initial_x
    y = _initial_y
    if not (_initial_x < 100 and _initial_y < 100):
        return
    while x < 100 and y < 100:
        x = x + 1
        y = y + 1
    assert x == 100 or y == 100
