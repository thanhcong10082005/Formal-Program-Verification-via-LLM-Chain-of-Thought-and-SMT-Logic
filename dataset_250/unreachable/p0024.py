def unreach_reverse_triangle(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    ax = -x if x < 0 else x
    ay = -y if y < 0 else y
    s = x + y
    asum = -s if s < 0 else s
    if asum > ax + ay:
        assert 1 == 0
