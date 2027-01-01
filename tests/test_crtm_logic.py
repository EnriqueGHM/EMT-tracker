from clients.crtm_widgets_client import (
    parse_cod_issue, is_real_time, is_estimated, mark_ghost_buses, THEORETICAL_FLAG)


def test_parse_cod_issue_real():
    flag, exp = parse_cod_issue("8__631____1_19:15:00_1_r.__75_8__631___")
    assert flag == "r."
    assert exp == "75"
    assert is_real_time(flag)


def test_parse_cod_issue_theoretical():
    flag, exp = parse_cod_issue("8__635____7_20:20:00_1_-__13_8__635___")
    assert flag == THEORETICAL_FLAG
    assert exp == "13"
    assert not is_real_time(flag)


def test_parse_cod_issue_empty():
    assert parse_cod_issue("") == (THEORETICAL_FLAG, "")
    assert parse_cod_issue(None) == (THEORETICAL_FLAG, "")


def test_estimated_flags():
    assert is_estimated("e.") and is_estimated("u.") and is_estimated("E.")


def test_ghost_detection():
    arrivals = [
        {"codLine": "8__631___", "direction": 1,
         "codIssue": "8__631____1_19:15:00_1_r.__1_8__631___",
         "time": "2026-12-30T19:15:00+01:00"},
        {"codLine": "8__631___", "direction": 1,
         "codIssue": "8__631____1_19:17:00_1_-__2_8__631___",
         "time": "2026-12-30T19:17:00+01:00"},
    ]
    out = mark_ghost_buses("8_test", arrivals, "2026-12-30T19:00:00+01:00")
    assert out[0]["_is_ghost"] is False
    assert out[1]["_is_ghost"] is True


def test_stale_detection():
    arrivals = [{"codLine": "8__1___", "direction": 1,
                 "codIssue": "8__1____1_18:00:00_1_-__1_8__1___",
                 "time": "2026-12-30T18:00:00+01:00"}]
    out = mark_ghost_buses("8_stale", arrivals, "2026-12-30T19:00:00+01:00")
    assert out[0]["_is_stale"] is True
