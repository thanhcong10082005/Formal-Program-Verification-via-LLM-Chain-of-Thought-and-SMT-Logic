def unreach_antisym_strict(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    if x < y and y <= x:
        assert x == x + 1
