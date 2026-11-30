def main(_initial_i: int, _initial_k: int, _initial_n: int):
    i = _initial_i
    k = _initial_k
    n = _initial_n
    if not (_initial_i == 0 and _initial_k == 0 and (n > 0)):
        return
    while i <= n:
        i = i + 1
        k = k + 1
    assert i == k and k == n
