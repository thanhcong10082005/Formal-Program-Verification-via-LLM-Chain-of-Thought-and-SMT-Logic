def main(_initial_i: int):
    i = _initial_i
    if not (_initial_i >= 0 and _initial_i <= 200):
        return
    while i >= 0:
        i = i - 1
    assert i >= 0
