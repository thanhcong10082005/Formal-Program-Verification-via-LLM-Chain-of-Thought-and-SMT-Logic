def mbpp_median_of_three_bug(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if a <= b and b <= c:
        med = b
    elif b <= a and a <= c:
        med = a
    else:
        med = c
    assert (med == b and ((a <= b and b <= c) or (c <= b and b <= a))) or (med == a and ((b <= a and a <= c) or (c <= a and a <= b))) or (med == c and ((a <= c and c <= b) or (b <= c and c <= a)))
