def unreach_max_below_input(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    if a >= b:
        m = a
    else:
        m = b
    if m < a:
        assert a < a
