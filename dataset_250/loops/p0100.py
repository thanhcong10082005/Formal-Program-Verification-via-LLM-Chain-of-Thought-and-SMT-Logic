def main(_initial_a: int, _initial_b: int):
    a = _initial_a
    b = _initial_b
    if not a <= 1000000:
        return
    if not (0 <= b and b <= 1000000):
        return
    res = a
    cnt = b
    while cnt >= 0:
        cnt = cnt - 1
        res = res + 1
    assert res == a + b
