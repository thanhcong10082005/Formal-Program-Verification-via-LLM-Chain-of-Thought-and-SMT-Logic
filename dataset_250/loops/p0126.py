def main(_initial_size: int, _initial_z: int, _initial_y: int):
    size = _initial_size
    z = _initial_z
    y = _initial_y
    x = 1
    while x < size:
        x = x + 1
        if z <= y:
            y = z
    if size > 0:
        assert z >= y
