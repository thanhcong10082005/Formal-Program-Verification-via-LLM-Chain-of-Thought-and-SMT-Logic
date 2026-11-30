def main(_initial_x: int, _initial_y: int):
    x = _initial_x
    y = _initial_y
    if not _initial_x < y:
        return
    while x < y:
        x = x + 100
    assert x >= y and x <= y + 99
