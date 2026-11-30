def main(_initial_LARGE_INT: int, _initial_j: int):
    LARGE_INT = _initial_LARGE_INT
    j = _initial_j
    i = 0
    k = 0
    while i < LARGE_INT:
        if not (1 <= j and j < LARGE_INT):
            return
        i = i + j
        k = k + 1
    assert k <= LARGE_INT
