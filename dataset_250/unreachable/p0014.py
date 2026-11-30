def unreach_euclid_div(_initial_n):
    n = _initial_n
    q = n // 4
    r = n % 4
    if 4 * q + r != n:
        assert 0 == 1
