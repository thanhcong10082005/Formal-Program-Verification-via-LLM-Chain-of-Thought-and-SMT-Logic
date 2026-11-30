def main(_initial_j: int, _initial_n: int, _initial_k: int):
    j = _initial_j
    n = _initial_n
    k = _initial_k
    if not (_initial_j == n and _initial_k == n and (n > 0)):
        return
    while j > 0 and n > 0:
        j = j - 1
        k = k - 1
    assert k == 0
