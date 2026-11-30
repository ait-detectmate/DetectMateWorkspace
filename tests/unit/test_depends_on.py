import re

import pytest
from fakes import FakeGh

from dmws.depends_on import DependsOnError, PrRef, parse_depends_on, resolve_pr_sha
from dmws.github import PullInfo
from helpers import sha

SERVICE = "ait-detectmate/DetectMateService"


def test_short_and_url_forms():
    body = "x\nDepends-On: ait-detectmate/DetectMateService#123\n" \
           "depends-on: https://github.com/ait-detectmate/DetectMateWorkspace/pull/4\n"
    assert parse_depends_on(body, "DetectMateLibrary") == [PrRef("DetectMateService", 123),
                                                           PrRef("DetectMateWorkspace", 4)]


def test_crlf_and_null_bodies():
    assert parse_depends_on("a\r\nDepends-On: ait-detectmate/DetectMateLibrary#7\r\n", None) == [
        PrRef("DetectMateLibrary", 7)]
    assert parse_depends_on(None, None) == [] and parse_depends_on("", None) == []


def test_mid_line_mentions_are_ignored():
    assert parse_depends_on("we could add Depends-On: ait-detectmate/DetectMateService#1",
                            None) == []


@pytest.mark.parametrize("line", [
    "Depends-On: other-org/DetectMateService#1",
    "Depends-On: ait-detectmate/DetectMateWebsite#1",
    "Depends-On: ait-detectmate/DetectMateLibrary#9",        # own repo
    "Depends-On: DetectMateService 12",
])
def test_bad_lines_fail_loudly_quoting_the_line(line):
    with pytest.raises(DependsOnError, match=re.escape(line.split(": ", 1)[1])):
        parse_depends_on(line, "DetectMateLibrary")


def test_two_prs_for_one_repo_fail():
    body = "Depends-On: ait-detectmate/DetectMateService#1\n" \
           "Depends-On: ait-detectmate/DetectMateService#2"
    with pytest.raises(DependsOnError, match="DetectMateService#2"):
        parse_depends_on(body, None)


def test_resolve_pr_sha_head_and_merged():
    gh = FakeGh(pulls={
        (SERVICE, 1): PullInfo(1, "open", False, sha("b"), sha("c")),
        (SERVICE, 2): PullInfo(2, "closed", True, sha("d"), sha("e")),
    })
    assert resolve_pr_sha(gh, PrRef("DetectMateService", 1)) == (sha("b"), "head")
    assert resolve_pr_sha(gh, PrRef("DetectMateService", 2)) == (sha("e"), "merged")


def test_closed_unmerged_pr_fails():
    gh = FakeGh(pulls={(SERVICE, 3): PullInfo(3, "closed", False, sha("b"), None)})
    with pytest.raises(DependsOnError, match="closed without merging"):
        resolve_pr_sha(gh, PrRef("DetectMateService", 3))
