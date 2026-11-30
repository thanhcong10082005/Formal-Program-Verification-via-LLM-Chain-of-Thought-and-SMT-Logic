def mbpp_calculate_loss_bug(_initial_cost, _initial_sell):
    cost = _initial_cost
    sell = _initial_sell
    if cost >= sell:
        loss = sell - cost
    else:
        loss = 0
    if cost >= 0 and sell >= 0:
        assert loss >= 0
