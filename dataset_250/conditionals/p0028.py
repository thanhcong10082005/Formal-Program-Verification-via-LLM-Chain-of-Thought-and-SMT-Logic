def mbpp_month_31_days_bug(_initial_m):
    m = _initial_m
    if m % 2 == 1:
        res = 1
    else:
        res = 0
    if 1 <= m and m <= 12:
        assert not (m == 8) or res == 1
