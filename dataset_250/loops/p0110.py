def main(_initial_x: int, _initial_y: int):
    x = _initial_x
    y = _initial_y
    if not (_initial_x == _initial_y and _initial_x >= 0):
        return
    while x >= 0:
        x = x - 1
        y = y - 1
    assert y >= 0
