import pytest

from dmws.github import PullReviews
from dmws.review_state import REVIEW_STATES, review_state


def r(**kw):
    values = {"author": "lee", "draft": False, "decision": None, "requested_users": frozenset(),
              "team_requested": False, "opinions": {}, "reviewers": frozenset()}
    values.update({k: frozenset(v) if isinstance(v, set) else v for k, v in kw.items()})
    return PullReviews(**values)


CHANGES = {"decision": "CHANGES_REQUESTED", "opinions": {"ip": "CHANGES_REQUESTED"}, "reviewers": {"ip"}}


@pytest.mark.parametrize("reviews, expected", [
    pytest.param(r(draft=True, decision="APPROVED", opinions={"ip": "APPROVED"}, reviewers={"ip"}),
                 "Draft", id="draft-wins"),
    pytest.param(r(), "No reviewer", id="nothing"),
    pytest.param(r(reviewers={"lee"}, opinions={}), "No reviewer", id="own-comment"),
    pytest.param(r(requested_users={"ip"}), "Review requested", id="user-requested"),
    pytest.param(r(team_requested=True), "Review requested", id="team-requested"),
    pytest.param(r(reviewers={"ip"}), "Review requested", id="commented"),
    pytest.param(r(**CHANGES), "Changes requested", id="changes"),
    pytest.param(r(**CHANGES, requested_users={"ip"}), "Review requested", id="changes-rerequested"),
    pytest.param(r(**CHANGES, requested_users={"vb"}), "Changes requested", id="changes-other-requested"),
    pytest.param(r(decision="CHANGES_REQUESTED", opinions={"ip": "CHANGES_REQUESTED", "vb": "APPROVED"},
                   reviewers={"ip", "vb"}), "Changes requested", id="changes-beats-approval"),
    pytest.param(r(decision="APPROVED", opinions={"ip": "APPROVED"}, reviewers={"ip"}),
                 "Approved", id="approved-decision"),
    pytest.param(r(decision=None, opinions={"ip": "APPROVED"}, reviewers={"ip"}),
                 "Approved", id="approved-no-rules"),
    pytest.param(r(decision="REVIEW_REQUIRED", opinions={"ip": "APPROVED"}, reviewers={"ip"}),
                 "Review requested", id="approval-not-enough"),
    pytest.param(r(opinions={"lee": "APPROVED"}, reviewers={"lee"}), "No reviewer", id="own-opinion-ignored"),
])
def test_review_state(reviews, expected):
    assert review_state(reviews) == expected


def test_review_states_order():
    assert REVIEW_STATES == ("Draft", "No reviewer", "Review requested", "Changes requested", "Approved")
