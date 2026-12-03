from dmws.repos import BOARD_REPOS, CHILDREN, REPO_NAMES, advance_suites, get_repo, pr_suites

import pytest


def test_pr_suites_follow_the_downstream_table():
    assert pr_suites({"DetectMatePerformance"}) == ["fast", "library", "service"]
    assert pr_suites({"DetectMateLibrary"}) == ["fast", "service"]
    assert pr_suites({"DetectMateService"}) == ["fast"]
    assert pr_suites({"DetectMateDataset"}) == ["fast"]
    assert pr_suites({"DetectMateWorkspace"}) == ["fast"]
    assert pr_suites(set()) == ["fast"]


def test_advance_suites_run_every_suite_whose_inputs_changed():
    assert advance_suites({"DetectMateLibrary"}) == ["fast", "library", "service"]
    assert advance_suites({"DetectMateService"}) == ["fast", "service"]
    assert advance_suites({"DetectMateDataset", "DetectMateWorkspace"}) == ["fast"]


def test_repos_in_dependency_order_with_tracked_branches():
    assert REPO_NAMES == ("DetectMatePerformance", "DetectMateLibrary", "DetectMateService",
                          "DetectMateDataset", "DetectMateWorkspace")
    assert get_repo("DetectMateWorkspace").branch == "main"
    assert {get_repo(n).branch for n in CHILDREN} == {"development"}


def test_slug_and_unknown_repo():
    assert get_repo("DetectMateLibrary").slug == "ait-detectmate/DetectMateLibrary"
    with pytest.raises(ValueError, match="unknown repo"):
        get_repo("Nope")


def test_board_repos_are_the_synced_repos():
    assert BOARD_REPOS == ("DetectMateLibrary", "DetectMateService", "DetectMatePerformance",
                           "DetectMateDataset", "DetectMateWorkspace", "fluent-plugin-nng",
                           "fluent-plugin-detectmate", "DetectMateWebsite")
