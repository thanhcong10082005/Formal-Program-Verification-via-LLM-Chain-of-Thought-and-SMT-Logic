def mbpp_opposite_sign_bug(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    if (a <= 0 and b >= 0) or (a >= 0 and b <= 0):
        opp = 1
    else:
        opp = 0
    assert not (a == 0 and b == 0) or opp == 0
