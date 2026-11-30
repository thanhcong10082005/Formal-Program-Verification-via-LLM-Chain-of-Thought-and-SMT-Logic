def pentagon_perimeter(_initial_side):
    side = _initial_side
    perimeter = 5 * side
    if side > 0:
        assert perimeter == 5 * side and perimeter > side
