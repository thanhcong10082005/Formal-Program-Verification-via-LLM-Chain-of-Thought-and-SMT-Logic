def mbpp_median_of_three(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if (a <= b and b <= c) or (c <= b and b <= a):
        med = b
    elif (b <= a and a <= c) or (c <= a and a <= b):
        med = a
    else:
        med = c
    assert (med == a or med == b or med == c) and not (med < a and med < b and med < c)
