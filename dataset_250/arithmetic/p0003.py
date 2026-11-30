def is_equal_to_sum_even(_initial_n):
    n = _initial_n
    res = 1 if (n % 2 == 0 and n >= 8) else 0
    assert (res == 1) == (n % 2 == 0 and n >= 8)
