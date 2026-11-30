def main(_initial_r: int, _initial_i: int, _initial_j: int):
    r = _initial_r
    i = _initial_i
    j = _initial_j
    if not r > _initial_i + _initial_j:
        return
    while i > 0:
        i = i - 1
        j = j + 1
    assert r > i + j
