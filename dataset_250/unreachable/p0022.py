def unreach_mutex_flags(_initial_n):
    n = _initial_n
    f1 = 0
    f2 = 0
    if n >= 0:
        f1 = 1
    else:
        f2 = 1
    if f1 == 1 and f2 == 1:
        assert n != n
