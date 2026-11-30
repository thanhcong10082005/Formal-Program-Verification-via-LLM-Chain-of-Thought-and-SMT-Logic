def unreach_transitive_cycle(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    if a < b and b < c and c <= a:
        assert a > b
