def main(_initial_x: int, _initial_z: int, _initial_tmp: int):
    x = _initial_x
    z = _initial_z
    tmp = _initial_tmp
    if not _initial_x > -100:
        return
    if not _initial_x < 200:
        return
    if not _initial_z > 100:
        return
    if not _initial_z < 200:
        return
    while x < 100 and z > 100:
        if tmp != 0:
            x = x + 1
        else:
            x = x - 1
            z = z - 1
    assert x >= 100 or z <= 100
