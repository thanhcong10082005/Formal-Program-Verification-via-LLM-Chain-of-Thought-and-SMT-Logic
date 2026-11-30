def unreach_avg_exceeds_max(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    avg = (a + b) // 2
    if a <= b and avg > b:
        assert a > b
