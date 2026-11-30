def ceil_div3_bug(_initial_n):
    n = _initial_n
    q = (n + 1) // 3
    if n >= 0:
        assert 3 * q >= n
