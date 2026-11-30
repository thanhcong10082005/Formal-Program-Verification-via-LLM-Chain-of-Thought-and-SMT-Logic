def unreach_triple_identity(_initial_x):
    x = _initial_x
    a = x + x
    b = a + x
    if b != 3 * x:
        assert 1 == 0
