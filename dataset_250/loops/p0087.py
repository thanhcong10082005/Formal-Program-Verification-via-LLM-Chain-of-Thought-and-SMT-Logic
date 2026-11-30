def main(_initial_x: int, _initial_y: int):
    x = _initial_x
    y = _initial_y
    if not _initial_x < _initial_y:
        return
    while x < y:
        if x < 0 and y < 0:
            x = x + 7
            y = y - 10
        if x < 0 and y >= 0:
            x = x + 7
            y = y + 3
        else:
            x = x + 10
            y = y + 3
    assert x >= y and x <= y + 16
