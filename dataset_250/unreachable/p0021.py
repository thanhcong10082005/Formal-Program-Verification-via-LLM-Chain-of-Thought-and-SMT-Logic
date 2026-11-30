def unreach_signum_two(_initial_x):
    x = _initial_x
    if x > 0:
        s = 1
    elif x < 0:
        s = -1
    else:
        s = 0
    if s == 2 or s == -2:
        assert 1 == 0
