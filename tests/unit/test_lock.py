import re

import pytest
from helpers import make_lock, sha

from dmws.lock import LockError, dump_lock, initial_lock, now_utc, parse_lock
from dmws.repos import REPO_NAMES


def test_lock_round_trip_is_stable():
    lock = make_lock({"DetectMateLibrary": sha("b")})
    assert parse_lock(dump_lock(lock)) == lock
    assert dump_lock(parse_lock(dump_lock(lock))) == dump_lock(lock)


def test_with_shas_bumps_only_changed_repos():
    new = make_lock().with_shas({**make_lock().shas(), "DetectMateService": sha("c")},
                                "2026-11-30T00:00:00Z")
    assert new.pins["DetectMateService"].advanced_at == "2026-11-30T00:00:00Z"
    assert new.pins["DetectMateLibrary"].advanced_at == "2026-01-01T00:00:00Z"


def test_parse_rejects_missing_repo_and_bad_sha():
    text = dump_lock(make_lock())
    missing = text.replace("[DetectMateDataset]", "[Other]")
    with pytest.raises(LockError, match="DetectMateDataset"):
        parse_lock(missing)
    bad = text.replace(sha("a"), "XYZ", 1)
    with pytest.raises(LockError, match="XYZ"):
        parse_lock(bad)
    upper = text.replace(sha("a"), sha("A"), 1)
    with pytest.raises(LockError, match="AAAA"):
        parse_lock(upper)


def test_dump_shape_and_order():
    text = dump_lock(make_lock())
    assert text.startswith("# Known-good DetectMate commits.")
    assert re.findall(r"^\[(\w+)\]$", text, re.M) == list(REPO_NAMES)
    assert 'slug = "ait-detectmate/DetectMatePerformance"' in text


def test_initial_lock_and_now_utc():
    lock = initial_lock({n: sha("d") for n in REPO_NAMES}, "2026-11-30T12:00:00Z")
    assert set(lock.shas().values()) == {sha("d")}
    assert lock.sha("DetectMateLibrary") == sha("d")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", now_utc())
