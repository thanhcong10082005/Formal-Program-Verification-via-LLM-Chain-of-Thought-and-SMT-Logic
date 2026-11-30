def is_equal_to_sum_even_bug(_initial_n):
    n = _initial_n
    res = 1 if n % 2 == 0 else 0
    if n >= 0:
        assert (res == 1) == (n % 2 == 0 and n >= 8)
