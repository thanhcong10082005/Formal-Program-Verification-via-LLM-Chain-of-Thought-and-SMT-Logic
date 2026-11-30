def median_trapezoid(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    med = (a + b) // 2
    if a > 0 and b > 0:
        assert med >= 1 and 2 * med <= a + b
