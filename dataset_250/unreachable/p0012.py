def unreach_clamp_violation(_initial_x):
    x = _initial_x
    if x < 0:
        c = 0
    elif x > 100:
        c = 100
    else:
        c = x
    if c < 0 or c > 100:
        assert 1 == 2
