def main(_initial_x: int):
    x = _initial_x
    if not _initial_x >= 0:
        return
    while x < 100 and x >= 0:
        x = x + 1
    assert x >= 100
