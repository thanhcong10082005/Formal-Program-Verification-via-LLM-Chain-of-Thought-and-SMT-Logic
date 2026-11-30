def unreach_mod_upper(_initial_n):
    n = _initial_n
    r = n % 5
    if r >= 5:
        assert r < 0
