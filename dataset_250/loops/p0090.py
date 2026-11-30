def main(_initial_x: int, _initial_z: int, _initial_tmp: int):
    x = _initial_x
    z = _initial_z
    tmp = _initial_tmp
    while x < 100 and 100 < z:
        if tmp != 0:
            x = x + 1
        else:
            x = x - 1
            z = z - 1
    assert 0 != 0
