def leap_year_century_bug(_initial_y):
    y = _initial_y
    if y % 4 == 0:
        leap = 1
    else:
        leap = 0
    if y > 0:
        assert not (y % 100 == 0 and y % 400 != 0) or leap == 0
