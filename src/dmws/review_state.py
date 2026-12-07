"""Decide which column of the board's Open PRs view a PR goes in."""

from dmws.github import PullReviews

DRAFT = "Draft"
NO_REVIEWER = "No reviewer"
REVIEW_REQUESTED = "Review requested"
CHANGES_REQUESTED = "Changes requested"
APPROVED = "Approved"
REVIEW_STATES: tuple[str, ...] = (DRAFT, NO_REVIEWER, REVIEW_REQUESTED, CHANGES_REQUESTED, APPROVED)


def review_state(reviews: PullReviews) -> str:
    """The PR's Review state; the first matching rule wins. The author's own reviews don't count."""
    if reviews.draft:
        return DRAFT
    own = {reviews.author} if reviews.author is not None else set()
    opinions = {login: state for login, state in reviews.opinions.items() if login not in own}
    reviewers = reviews.reviewers - own
    requested = reviews.requested_users - own
    # A reviewer who asked for changes and has been asked to review again no longer blocks.
    if any(state == "CHANGES_REQUESTED" and login not in requested for login, state in opinions.items()):
        return CHANGES_REQUESTED
    if reviews.decision == "APPROVED" or (reviews.decision is None and "APPROVED" in opinions.values()):
        return APPROVED
    if requested or reviews.team_requested or reviewers:
        return REVIEW_REQUESTED
    return NO_REVIEWER
