def main(_initial_n: int):
    n = _initial_n
    sn = 1
    i = 1
    while i <= n:
        i = i + 1
        sn = sn + 1
    if sn != n:
        assert sn == 0
