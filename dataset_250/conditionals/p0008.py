def mbpp_max_of_two(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    if a >= b:
        m = a
    else:
        m = b
    assert m >= a and m >= b and (m == a or m == b)
