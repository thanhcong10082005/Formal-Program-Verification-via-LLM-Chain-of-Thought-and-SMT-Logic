def unreach_linear_infeasible(_initial_x, _initial_y):
    x = _initial_x
    y = _initial_y
    if x + y >= 10 and x <= 3 and y <= 5:
        assert x > 100
