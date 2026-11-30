def unreach_swap_sum_change(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    s1 = a + b
    t = a
    u = b
    v = t
    s2 = u + v
    if s1 != s2:
        assert s1 > s2 + 10
