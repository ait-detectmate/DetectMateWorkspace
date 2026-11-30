from pathlib import Path

import pytest
from fakes import FakeGh
from helpers import make_lock, sha

from dmws import advance as adv
from dmws.advance import (
    ISSUE_LABEL, ISSUE_TITLE, AdvanceError, AdvanceOutcome, CandidateResult, advance,
    advance_command, attempt_marker, current_tips, make_run_candidate, read_marker, report,
)
from dmws.checkout import CheckoutError
from dmws.lock import dump_lock
from dmws.proc import CommandError
from dmws.repos import REPO_NAMES, REPOS

NOW = "2026-02-02T00:00:00Z"
LIB, SVC = "DetectMateLibrary", "DetectMateService"
WS_SLUG = "ait-detectmate/DetectMateWorkspace"


def tips(lib: str = "a", svc: str = "a") -> dict[str, str]:
    t = make_lock().shas()
    t[LIB] = sha(lib)
    t[SVC] = sha(svc)
    return t


def never_called(shas, suites):
    raise AssertionError("run_candidate must not be called")


def recording(calls, passed=True):
    def run(shas, suites):
        calls.append((shas, suites))
        return CandidateResult(passed, [] if passed else ["fast"])
    return run


def scripted(results):
    calls = []
    it = iter(results)

    def run(shas, suites):
        calls.append((shas, suites))
        ok = next(it)
        return CandidateResult(ok, [] if ok else ["fast"])
    run.calls = calls
    return run


def gh_for(t):
    return FakeGh(branches={(r.slug, r.branch): t[r.name] for r in REPOS})


def test_noop_when_tips_equal_lock():
    out = advance(make_lock(), make_lock().shas(), never_called, NOW)
    assert out.status == "noop"
    assert out.lock == make_lock()


def test_all_tips_pass_advances_everything_in_one_run():
    calls = []
    out = advance(make_lock(), tips(lib="b", svc="c"), recording(calls, passed=True), NOW)
    assert out.status == "advanced" and len(calls) == 1
    assert calls[0][1] == ["fast", "library", "service"]
    assert out.lock.sha(LIB) == sha("b")


def test_falls_back_to_singles_and_accumulates():
    run = scripted([False, True, False])
    out = advance(make_lock(), tips(lib="b", svc="c"), run, NOW)
    assert out.status == "partial"
    assert out.lock.sha(LIB) == sha("b") and out.lock.sha(SVC) == sha("a")
    assert out.failures == {SVC: ["fast"]}
    assert run.calls[2][0][LIB] == sha("b")


def test_all_singles_fail_is_blocked_with_input_lock():
    out = advance(make_lock(), tips(lib="b", svc="c"), scripted([False, False, False]), NOW)
    assert out.status == "blocked"
    assert out.lock == make_lock()
    assert set(out.failures) == {LIB, SVC}


def test_single_changed_repo_is_not_tested_twice():
    run = scripted([False])
    out = advance(make_lock(), tips(lib="b"), run, NOW)
    assert out.status == "blocked" and out.failures == {LIB: ["fast"]}
    assert len(run.calls) == 1


def test_no_lock_creates_initial_lock_or_blocks():
    calls = []
    out = advance(None, tips(), recording(calls, passed=True), NOW)
    assert out.status == "advanced" and out.lock.sha(LIB) == sha("a")
    assert calls[0][1] == ["fast", "library", "service"]
    out = advance(None, tips(), recording([], passed=False), NOW)
    assert out.status == "blocked" and out.lock is None
    assert set(out.failures) == set(REPO_NAMES)


def test_current_tips_keeps_locked_sha_for_missing_branch():
    t = tips(lib="b")
    gh = gh_for(t)
    del gh.branches[(f"ait-detectmate/{LIB}", "development")]
    assert current_tips(gh, make_lock())[LIB] == sha("a")
    with pytest.raises(AdvanceError, match=LIB):
        current_tips(gh, None)


def test_marker_round_trip():
    t = tips(lib="b")
    body = "text\n\n" + attempt_marker(t)
    assert read_marker(body) == t
    assert read_marker("no marker") is None
    assert read_marker("<!-- dmws-attempt: {bad -->") is None
    assert read_marker("") is None


def blocked(lib="b"):
    return AdvanceOutcome("blocked", make_lock(), {LIB: ["fast", "library"]}), tips(lib=lib)


def test_report_creates_issue_with_marker_and_run_url():
    gh = FakeGh()
    out, t = blocked()
    report(gh, out, t, "http://run/1")
    body = gh.issues[1]["body"]
    assert gh.issues[1]["title"] == ISSUE_TITLE and gh.issues[1]["label"] == ISSUE_LABEL
    assert "http://run/1" in body
    assert f"[{sha('b')[:7]}](https://github.com/ait-detectmate/{LIB}/commit/{sha('b')})" in body
    assert "fast, library" in body
    assert "Close this issue or dispatch advance-lock with retry to test again." in body
    assert body.splitlines()[-1] == attempt_marker(t)


def test_report_closes_issue_on_advance():
    gh = FakeGh()
    out, t = blocked()
    report(gh, out, t, "u")
    report(gh, AdvanceOutcome("advanced", make_lock(), {}), t, "http://run/2")
    assert gh.calls[-1] == ("close", 1, "Lock advanced. http://run/2")


def test_report_is_silent_when_failures_unchanged():
    gh = FakeGh()
    out, t = blocked()
    report(gh, out, t, "u1")
    gh.calls.clear()
    report(gh, out, t, "u2")
    assert gh.calls == []


def test_report_edits_and_comments_when_failures_change():
    gh = FakeGh()
    out, t = blocked()
    report(gh, out, t, "u1")
    out2 = AdvanceOutcome("blocked", make_lock(), {LIB: ["service"]})
    report(gh, out2, t, "u2")
    kinds = [c[0] for c in gh.calls[1:]]
    assert kinds == ["edit", "comment"]
    assert gh.calls[-1] == ("comment", 1, "Still blocked, failures changed. u2")


def test_report_updates_marker_only_when_tips_change_with_same_failures():
    gh = FakeGh()
    out, t = blocked("b")
    report(gh, out, t, "u1")
    gh.calls.clear()
    t2 = tips(lib="b", svc="c")
    report(gh, out, t2, "u2")
    assert [c[0] for c in gh.calls] == ["edit"]
    assert read_marker(gh.issues[1]["body"]) == t2


def test_report_noop_and_skipped_write_nothing():
    gh = FakeGh()
    for status in ("noop", "skipped"):
        report(gh, AdvanceOutcome(status, make_lock(), {}), tips(), "u")
    assert gh.calls == []


def test_skips_when_open_issue_marker_matches_tips(tmp_path):
    lock_file = tmp_path / "ecosystem.lock"
    lock_file.write_text(dump_lock(make_lock()))
    t = tips(lib="b")
    gh = gh_for(t)
    gh.create_issue(WS_SLUG, ISSUE_TITLE, "x\n" + attempt_marker(t), ISSUE_LABEL)
    gh.calls.clear()
    out = advance_command(lock_file, gh, never_called, "u", retry=False)
    assert out.status == "skipped" and gh.calls == []


def test_retry_ignores_the_marker(tmp_path):
    lock_file = tmp_path / "ecosystem.lock"
    lock_file.write_text(dump_lock(make_lock()))
    t = tips(lib="b")
    gh = gh_for(t)
    gh.create_issue(WS_SLUG, ISSUE_TITLE, "x\n" + attempt_marker(t), ISSUE_LABEL)
    calls = []
    out = advance_command(lock_file, gh, recording(calls, passed=True), "u", retry=True)
    assert out.status == "advanced" and len(calls) == 1
    assert sha("b") in lock_file.read_text()
    assert gh.issues[1]["open"] is False


def test_missing_lock_file_means_no_lock(tmp_path):
    lock_file = tmp_path / "ecosystem.lock"
    gh = gh_for(tips())
    out = advance_command(lock_file, gh, recording([], passed=True), "", retry=False)
    assert out.status == "advanced" and lock_file.exists()


def test_run_candidate_reports_setup_failure_and_cleans_up(tmp_path, monkeypatch):
    def boom(root, shas):
        root.mkdir(parents=True)
        raise CheckoutError("nope")

    monkeypatch.setattr(adv, "checkout", boom)
    r = make_run_candidate(tmp_path, None)(tips(), ["fast"])
    assert r == CandidateResult(False, ["setup"])
    assert list(tmp_path.iterdir()) == []


def test_run_candidate_runs_every_suite_and_cleans_up(tmp_path, monkeypatch):
    seen = []

    def fake_suite(name, root):
        seen.append(name)
        if name == "library":
            raise CommandError.__new__(CommandError)
        return 1 if name == "fast" else 0

    monkeypatch.setattr(adv, "checkout", lambda root, shas: root.mkdir(parents=True))
    monkeypatch.setattr(adv, "build_performance", lambda root, cache: Path("x"))
    monkeypatch.setattr(adv, "run_suite", fake_suite)
    r = make_run_candidate(tmp_path, None)(tips(), ["fast", "library", "service"])
    assert seen == ["fast", "library", "service"]
    assert r == CandidateResult(False, ["fast", "library"])
    assert list(tmp_path.iterdir()) == []
