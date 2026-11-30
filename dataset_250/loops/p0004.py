def main(_initial_i: int, _initial_j: int, _initial_k: int):
    i = _initial_i
    j = _initial_j
    k = _initial_k
    if not (_initial_i == 0 and _initial_j == 0):
        return
    while i <= k:
        i = i + 1
        j = j + 1
    assert j == i
