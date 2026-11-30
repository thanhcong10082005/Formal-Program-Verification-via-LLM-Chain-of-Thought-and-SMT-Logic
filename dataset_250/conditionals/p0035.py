def tax_bracket_cliff_bug(_initial_inc):
    inc = _initial_inc
    if inc <= 100:
        net = inc
    else:
        net = inc - 20
    if inc >= 0:
        assert not (inc > 100) or net >= 100
