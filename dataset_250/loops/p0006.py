def main(_initial_i: int, _initial_j: int, _initial_k: int):
    i = _initial_i
    j = _initial_j
    k = _initial_k
    if not (_initial_i < j and _initial_k > 0):
        return
    while i < j:
        k = k + 1
        i = i + 1
    assert k > j - i
