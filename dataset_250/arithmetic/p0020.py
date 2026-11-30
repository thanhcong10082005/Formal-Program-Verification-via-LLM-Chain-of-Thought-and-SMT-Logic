def square_perimeter_bug(_initial_side):
    side = _initial_side
    perimeter = 4 * side
    if side >= 0:
        assert perimeter >= 4
