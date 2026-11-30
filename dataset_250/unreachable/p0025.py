def unreach_mod6_mod2(_initial_n):
    n = _initial_n
    if n % 6 == 4 and n % 2 == 1:
        assert n == n + 1
