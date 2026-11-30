def unreach_sum_diff_odd(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    s = x + y
    d = x - y
    if (s + d) != 2 * x:
        assert x == x + 100
