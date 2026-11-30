def clover_is_even(_initial_x):
    x = _initial_x
    flag = 0
    if x % 2 == 0:
        flag = 1
    assert (flag == 1) == (x % 2 == 0)
