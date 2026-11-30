def unreach_strict_interval(_initial_a):
    a = _initial_a
    if a > 10 and a < 5:
        assert 1 == 0
