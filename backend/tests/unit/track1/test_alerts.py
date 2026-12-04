"""R13: the three 14B alerts and the watchdog fire AND clear, once each, with the recovery condition honoured."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from core.config import AlertsCfg
from core.observe.alerts import BURN, REVERT, STALLED, WATCHDOG, Inputs, evaluate

CFG = AlertsCfg()
T0 = datetime(2026, 12, 3, 2, 0, tzinfo=UTC)


def step(state, now, **kw):
    return evaluate(Inputs(**kw), state, now, CFG, 14.4)


def kinds(tr):
    return [(t.alert, t.kind) for t in tr]


def test_the_watchdog_fires_once_and_never_clears() -> None:
    st, tr = step({}, T0, heartbeat_age_s=1)
    assert (WATCHDOG, "fired") in kinds(tr)
    for i in range(1, 6):
        st, tr = step(st, T0 + timedelta(seconds=15 * i), heartbeat_age_s=1)
        assert WATCHDOG not in [t.alert for t in tr] and st[WATCHDOG]["state"] == "firing"


def test_burn_page_fires_on_both_windows_and_clears_when_the_short_window_resets() -> None:
    st, tr = step({}, T0, burn_1h=44.8, burn_5m=98.9, heartbeat_age_s=1)
    assert (BURN, "fired") in kinds(tr) and st[BURN]["state"] == "firing"
    st, tr = step(st, T0 + timedelta(seconds=15), burn_1h=44.0, burn_5m=98.0, heartbeat_age_s=1)
    assert BURN not in [t.alert for t in tr]  # still firing: no duplicate fired event
    st, tr = step(
        st, T0 + timedelta(seconds=30), burn_1h=40.0, burn_5m=3.0, heartbeat_age_s=1
    )  # 1h still high, 5m recovered
    assert (BURN, "cleared") in kinds(tr) and st[BURN]["state"] == "ok"


def test_a_single_window_never_fires_the_burn_alert() -> None:
    st, tr = step({}, T0, burn_1h=2.0, burn_5m=99.0, heartbeat_age_s=1)
    assert BURN not in [t.alert for t in tr]
    st, tr = step({}, T0, burn_1h=99.0, burn_5m=2.0, heartbeat_age_s=1)
    assert BURN not in [t.alert for t in tr]


def test_worker_stalled_fires_when_the_heartbeat_is_45_seconds_old_and_clears_on_recovery() -> None:
    st, tr = step({}, T0, heartbeat_age_s=20)  # crossed 15 s five seconds ago
    assert st[STALLED]["state"] == "pending" and STALLED not in [t.alert for t in tr]
    st, tr = step(st, T0 + timedelta(seconds=15), heartbeat_age_s=35)
    assert st[STALLED]["state"] == "pending"
    st, tr = step(st, T0 + timedelta(seconds=25), heartbeat_age_s=45)  # 15 s threshold + 30 s of staleness
    assert (STALLED, "fired") in kinds(tr) and st[STALLED]["state"] == "firing"
    st, tr = step(st, T0 + timedelta(seconds=41), heartbeat_age_s=2, queue_age_s=3)
    assert (STALLED, "cleared") in kinds(tr) and st[STALLED]["state"] == "ok"


def test_a_late_first_poll_pages_immediately() -> None:
    st, tr = step({}, T0, heartbeat_age_s=46)  # the first look is already past 15 s + 30 s
    assert (STALLED, "fired") in kinds(tr) and st[STALLED]["state"] == "firing"


def test_a_stale_queue_alone_stalls_the_worker() -> None:
    st, _ = step({}, T0, heartbeat_age_s=1, queue_age_s=61)
    st, tr = step(st, T0 + timedelta(seconds=31), heartbeat_age_s=1, queue_age_s=92)
    assert (STALLED, "fired") in kinds(tr)


def test_a_blip_shorter_than_30_seconds_never_fires() -> None:
    st, _ = step({}, T0, heartbeat_age_s=20)
    st, tr = step(st, T0 + timedelta(seconds=10), heartbeat_age_s=2)
    assert STALLED not in [t.alert for t in tr] and st[STALLED]["state"] == "ok"


def test_self_heal_revert_fires_on_a_revert_and_clears_after_five_quiet_minutes() -> None:
    st, tr = step({}, T0, heartbeat_age_s=1, reverts_in_window=1)
    assert (REVERT, "fired") in kinds(tr)
    st, tr = step(st, T0 + timedelta(seconds=60), heartbeat_age_s=1, reverts_in_window=1)
    assert REVERT not in [t.alert for t in tr]
    st, tr = step(st, T0 + timedelta(seconds=301), heartbeat_age_s=1, reverts_in_window=0)
    assert (REVERT, "cleared") in kinds(tr)


def test_each_firing_episode_has_its_own_key_so_two_evaluators_write_one_event() -> None:
    _, a = step({}, T0, burn_1h=50, burn_5m=50, heartbeat_age_s=1)
    _, b = step({}, T0, burn_1h=50, burn_5m=50, heartbeat_age_s=1)
    assert [t.key for t in a if t.alert == BURN] == [t.key for t in b if t.alert == BURN]
    _, c = step({}, T0 + timedelta(seconds=15), burn_1h=50, burn_5m=50, heartbeat_age_s=1)
    assert [t.key for t in c if t.alert == BURN] != [t.key for t in a if t.alert == BURN]
