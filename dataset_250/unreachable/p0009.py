def main(_initial_x):
    x = _initial_x
    if x < 0:
        ax = -x
    else:
        ax = x
    if ax < 0:
        assert ax == -1
