def unreach_avg_below_min(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    avg = (a + b) // 2
    if a <= b and avg < a:
        assert b < a
