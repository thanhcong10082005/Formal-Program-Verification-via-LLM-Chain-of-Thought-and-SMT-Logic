def mbpp_month_30_days(_initial_m):
    m = _initial_m
    if m == 4 or m == 6 or m == 9 or m == 11:
        res = 1
    else:
        res = 0
    if 1 <= m and m <= 12:
        assert not (res == 1) or (m >= 4 and m <= 11)
