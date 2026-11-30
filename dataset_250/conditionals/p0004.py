def clover_compare(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    if a == b:
        eq = 1
    else:
        eq = 0
    assert (eq == 1 and a == b) or (eq == 0 and a != b)
