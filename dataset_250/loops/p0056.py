def main(_initial_x: int):
    x = _initial_x
    j = 0
    i = 0
    y = 2
    while i <= x:
        i = i + 1
        j = j + y
    if i != j:
        assert y != 1
