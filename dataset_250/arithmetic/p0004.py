def compute_avg(_initial_a, _initial_b):
    a = _initial_a
    b = _initial_b
    avg = (a + b) // 2
    assert 2 * avg <= a + b and a + b <= 2 * avg + 1
