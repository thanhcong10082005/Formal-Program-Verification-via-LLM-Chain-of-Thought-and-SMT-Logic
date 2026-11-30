def mbpp_calculate_loss(_initial_cost, _initial_sell):
    cost = _initial_cost
    sell = _initial_sell
    if cost > sell:
        loss = cost - sell
    else:
        loss = 0
    if cost >= 0 and sell >= 0:
        assert loss >= 0 and (cost <= sell or loss == cost - sell)
