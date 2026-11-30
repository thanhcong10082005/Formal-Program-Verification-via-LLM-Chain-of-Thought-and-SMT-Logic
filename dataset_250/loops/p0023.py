def main(_initial_x: int):
    x = _initial_x
    if not _initial_x >= 0:
        return
    while x >= 0 and x < 10:
        x = x + 1
    assert x >= 10
