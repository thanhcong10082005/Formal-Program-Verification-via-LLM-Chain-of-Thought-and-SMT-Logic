def interval_overlap_bug(_initial_l1, _initial_r1, _initial_l2, _initial_r2):
    l1 = _initial_l1
    r1 = _initial_r1
    l2 = _initial_l2
    r2 = _initial_r2
    if l1 <= r2:
        ov = 1
    else:
        ov = 0
    if l1 <= r1 and l2 <= r2:
        assert not (r1 < l2) or ov == 0
