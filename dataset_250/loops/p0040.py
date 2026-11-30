def main(_initial_x: int):
    x = _initial_x
    j = 0
    i = 0
    y = 1
    while i <= x:
        i = i + 1
        j = j + y
    if y == 1:
        assert i == j
