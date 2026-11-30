def mbpp_is_break_even(_initial_cost, _initial_sell):
    cost = _initial_cost
    sell = _initial_sell
    diff = sell - cost
    if diff == 0:
        be = 1
    else:
        be = 0
    assert (be == 1) == (cost == sell)
