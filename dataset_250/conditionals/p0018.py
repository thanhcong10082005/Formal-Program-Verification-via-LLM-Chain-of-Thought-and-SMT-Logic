def max_of_three(_initial_a, _initial_b, _initial_c):
    a = _initial_a
    b = _initial_b
    c = _initial_c
    m = a
    if b > m:
        m = b
    if c > m:
        m = c
    assert m >= a and m >= b and m >= c and (m == a or m == b or m == c)
