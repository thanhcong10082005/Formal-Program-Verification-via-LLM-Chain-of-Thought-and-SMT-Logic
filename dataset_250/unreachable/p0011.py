def unreach_min_above_input(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    if a <= b:
        m = a
    else:
        m = b
    if m > b:
        assert b != b
