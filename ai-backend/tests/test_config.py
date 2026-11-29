def test_server_keep_alive_outlasts_the_tv_client_pool():
    from utubot.config import ServerConfig

    assert ServerConfig().keep_alive_s > 30


def test_class_watched_effort_sets_the_grid_cap():
    from utubot.config import WATCHED_EFFORT_GRID_FACTOR, Config

    cfg = Config()
    base = cfg.cuts.watched.max_grids
    normal = cfg.classes.for_class("normal")
    prime = cfg.classes.for_class("prime")
    # The normal class samples the configured cap (keyframes, factor 1.0) — unchanged.
    assert normal.watched_effort == "keyframes"
    assert normal.watched_grid_max_grids(base) == base
    # Prime defaults to standard effort and goes denser by the effort's factor.
    assert prime.watched_effort == "standard"
    assert prime.watched_grid_max_grids(base) == round(
        base * WATCHED_EFFORT_GRID_FACTOR["standard"]
    )
    assert prime.watched_grid_max_grids(base) > base
    # A denser prime effort samples even more grids.
    prime.watched_effort = "dense"
    assert prime.watched_grid_max_grids(base) == round(base * WATCHED_EFFORT_GRID_FACTOR["dense"])
    assert prime.watched_grid_max_grids(base) > round(base * WATCHED_EFFORT_GRID_FACTOR["standard"])
    # Never below one grid, even for a tiny cap.
    assert prime.watched_grid_max_grids(1) == 2
