def mod_eleven_bug(_initial_n):
    n = _initial_n
    q = n // 11
    r = n % 11
    assert r <= 9
