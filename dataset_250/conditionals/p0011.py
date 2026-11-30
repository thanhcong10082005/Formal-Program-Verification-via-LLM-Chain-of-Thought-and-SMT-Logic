def mbpp_month_31_days(_initial_m):
    m = _initial_m
    if m == 1 or m == 3 or m == 5 or m == 7 or m == 8 or m == 10 or m == 12:
        res = 1
    else:
        res = 0
    if 1 <= m and m <= 12:
        assert not (m == 2 or m == 4 or m == 6 or m == 9 or m == 11) or res == 0
