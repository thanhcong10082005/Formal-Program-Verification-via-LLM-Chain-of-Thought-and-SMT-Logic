def square_perimeter(_initial_side):
    side = _initial_side
    perimeter = 4 * side
    if side > 0:
        assert perimeter == 4 * side and perimeter >= 4
