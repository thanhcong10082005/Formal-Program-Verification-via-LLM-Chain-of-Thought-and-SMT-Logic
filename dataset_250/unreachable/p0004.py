def unreach_inc_contradiction(_initial_x):
    x = _initial_x
    y = x + 1
    if y <= x:
        assert y == x - 10
