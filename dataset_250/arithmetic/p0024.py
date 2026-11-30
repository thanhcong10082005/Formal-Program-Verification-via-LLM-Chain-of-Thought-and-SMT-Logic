def last_digit_neg_bug(_initial_n):
    n = _initial_n
    d = n - 10 * (n // 10)
    if n < 0:
        assert d > 0
