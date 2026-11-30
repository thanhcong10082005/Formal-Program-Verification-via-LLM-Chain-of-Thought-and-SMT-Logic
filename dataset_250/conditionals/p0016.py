def sv_lock_state_guard(_initial_cond1, _initial_cond2):
    c1 = _initial_cond1
    c2 = _initial_cond2
    lk1 = 0
    lk2 = 0
    if c1 != 0:
        lk1 = 1
    if c2 != 0:
        lk2 = 1
    if c1 != 0:
        lk1 = 0
    if c2 != 0:
        lk2 = 0
    assert lk1 == 0 and lk2 == 0
