def unreach_max3_contradiction(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    m = a
    if b > m:
        m = b
    if c > m:
        m = c
    if m < b:
        assert 0 == 1
