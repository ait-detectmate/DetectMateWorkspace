import pytest
from fakes import FakeGh

from dmws.depends_on import PrRef
from dmws.github import PrStatus
from dmws.merge_pair import MergePairError, merge_pair, parse_pr_url
from helpers import sha

LIB_SLUG = "ait-detectmate/DetectMateLibrary"
SVC_SLUG = "ait-detectmate/DetectMateService"
LIB = (LIB_SLUG, 5)
SVC = (SVC_SLUG, 9)
LIB_URL = f"https://github.com/{LIB_SLUG}/pull/5"
SVC_URL = f"https://github.com/{SVC_SLUG}/pull/9"
NEXT_STEP = ("merge the rest by hand, then run: "
             "gh workflow run advance-lock.yml -R ait-detectmate/DetectMateWorkspace")


def ok(c: str = "b") -> PrStatus:
    return PrStatus("OPEN", "APPROVED", sha(c), "SUCCESS")


def ready_gh(**kw) -> FakeGh:
    return FakeGh(statuses={LIB: ok("b"), SVC: ok("c")}, **kw)


def test_parse_pr_url():
    assert parse_pr_url(LIB_URL) == PrRef("DetectMateLibrary", 5)
    assert parse_pr_url("https://github.com/ait-detectmate/DetectMateWorkspace/pull/2") == PrRef(
        "DetectMateWorkspace", 2)


def test_refuses_and_merges_nothing_when_any_pr_not_ready():
    gh = FakeGh(statuses={LIB: PrStatus("OPEN", "REVIEW_REQUIRED", sha("b"), "SUCCESS"),
                          SVC: PrStatus("OPEN", "APPROVED", sha("c"), "FAILURE")})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL])
    msg = str(e.value)
    assert msg.startswith("not ready, nothing merged:")
    assert f"{LIB_URL}: not approved (review decision: REVIEW_REQUIRED)" in msg
    assert f"{SVC_URL}: ecosystem check is FAILURE" in msg
    assert not [c for c in gh.calls if c[0] == "merge"]


def test_readiness_problem_wording():
    gh = FakeGh(statuses={LIB: PrStatus("CLOSED", "", sha("b"), None),
                          SVC: PrStatus("OPEN", "APPROVED", sha("c"), "")})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [SVC_URL, LIB_URL])
    lines = str(e.value).splitlines()
    assert lines[0] == "not ready, nothing merged:"
    assert f"{LIB_URL}: state is CLOSED" in lines[1]
    assert f"{LIB_URL}: not approved (review decision: none)" in lines[2]
    assert f"{LIB_URL}: ecosystem check has no result yet" in lines[3]
    assert f"{SVC_URL}: ecosystem check has no result yet" in lines[4]
    assert gh.calls == []


def test_unreadable_status_is_collected():
    gh = FakeGh(statuses={SVC: ok("c")})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL])
    assert f"{LIB_URL}: could not read status:" in str(e.value)
    assert gh.calls == []


def test_merges_in_dependency_order_then_dispatches():
    gh = ready_gh()
    out: list[str] = []
    merge_pair(gh, [SVC_URL, LIB_URL], out=out.append)
    assert [c[:3] for c in gh.calls] == [("merge", LIB_SLUG, 5), ("merge", SVC_SLUG, 9),
                                         ("dispatch", "ait-detectmate/DetectMateWorkspace",
                                          "advance-lock.yml")]
    assert gh.calls[-1][3] == "main"
    assert out == [
        f"merged {LIB_URL}", f"merged {SVC_URL}",
        "dispatched advance-lock.yml: https://github.com/ait-detectmate/DetectMateWorkspace"
        "/actions/workflows/advance-lock.yml"]


def test_method_is_passed_to_merge():
    gh = ready_gh()
    merge_pair(gh, [LIB_URL, SVC_URL], method="squash", out=lambda s: None)
    assert [c[3] for c in gh.calls if c[0] == "merge"] == ["squash", "squash"]


def test_partial_failure_names_merged_and_unmerged_and_does_not_dispatch():
    gh = ready_gh(fail_merge={SVC})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL], out=lambda s: None)
    lines = str(e.value).splitlines()
    assert lines[0].startswith(f"merge of {SVC_URL} failed: ")
    assert lines[1:] == [f"merged: {LIB_URL}", f"not merged: {SVC_URL}", NEXT_STEP]
    assert [c[0] for c in gh.calls] == ["merge"]


def test_first_merge_failure_reports_none_merged():
    gh = ready_gh(fail_merge={LIB})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL], out=lambda s: None)
    lines = str(e.value).splitlines()
    assert lines[1:] == ["merged: none", f"not merged: {LIB_URL}, {SVC_URL}", NEXT_STEP]
    assert gh.calls == []


def test_dispatch_failure_after_all_merges():
    gh = ready_gh(fail_dispatch=True)
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL], out=lambda s: None)
    lines = str(e.value).splitlines()
    assert lines[0].startswith("all PRs merged but dispatching advance-lock.yml failed: ")
    assert lines[1] == NEXT_STEP
    assert len([c for c in gh.calls if c[0] == "merge"]) == 2


def test_rejects_single_url_same_repo_twice_and_foreign_urls():
    gh = ready_gh()
    bad = [
        [LIB_URL],
        [LIB_URL, LIB_URL],
        [LIB_URL, "https://github.com/ait-detectmate/DetectMateLibrary/pull/6"],
        [LIB_URL, "https://github.com/other-org/DetectMateService/pull/9"],
        [LIB_URL, "https://github.com/ait-detectmate/Unknown/pull/9"],
        [LIB_URL, SVC_URL + "/files"],
        [LIB_URL, "ait-detectmate/DetectMateService#9"],
    ]
    for urls in bad:
        with pytest.raises(MergePairError):
            merge_pair(gh, urls)
    assert gh.calls == []


def test_foreign_url_is_quoted_and_checked_before_any_status_read():
    gh = ready_gh()
    with pytest.raises(MergePairError, match="https://example.com/x"):
        merge_pair(gh, [LIB_URL, "https://example.com/x"])


def test_dry_run_checks_only():
    gh = ready_gh()
    out: list[str] = []
    merge_pair(gh, [LIB_URL, SVC_URL], dry_run=True, out=out.append)
    assert out == ["ready"]
    assert gh.calls == []
