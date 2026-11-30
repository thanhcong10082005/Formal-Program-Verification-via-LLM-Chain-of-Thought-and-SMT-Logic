def main(_initial_size: int):
    size = _initial_size
    sn = 0
    i = 1
    while i <= size:
        i = i + 1
        sn = sn + 1
    if sn != 0:
        assert sn == size
