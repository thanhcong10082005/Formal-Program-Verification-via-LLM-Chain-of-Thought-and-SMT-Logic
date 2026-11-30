def main(_initial_z: int, _initial_y: int):
    z = _initial_z
    y = _initial_y
    x = 0
    while x < 500:
        x = x + 1
        if z <= y:
            y = z
    assert z > y
