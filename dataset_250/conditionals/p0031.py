def sv_lock_mismatch_bug(_initial_c1, _initial_c2):
    c1 = _initial_c1
    c2 = _initial_c2
    lk = 0
    if c1 != 0:
        lk = 1
    if c2 != 0:
        lk = 0
    assert lk == 0
