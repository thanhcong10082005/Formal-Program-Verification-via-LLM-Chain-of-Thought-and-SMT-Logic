def last_digit(_initial_n):
    n = _initial_n
    d = n % 10
    if n >= 0:
        assert 0 <= d and d < 10 and (n - d) % 10 == 0
