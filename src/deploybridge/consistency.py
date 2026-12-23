"""Conservative English evidence contract for incident publication."""

import re
import unicodedata

from deploybridge.providers import Context

_NEGATIVE = re.compile(
    r"\b(?:no|not|never|none|without|absent|negative|false|denied|disproved|unconfirmed|excluded|ruled out|refuted|unaffected|normal|healthy|resolved|recovered|disproved|cleared|prevented|unlikely|cannot)\b|n['’]t\b"
)
_UNCERTAIN = re.compile(
    r"\b(?:maybe|might|may|could|unclear|unknown|uncertain|unverified|suspected|pending|possibly|potential|inconclusive|ambiguous|alleged|or|if|whether|possible|apparently|unavailable evidence)\b|\?"
)
_CONTRAST = re.compile(
    r"\b(?:but|however|instead|despite|contradicts?|conflicting|except|although|whereas|yet)\b"
)
_STATUS = r"(?:observed|confirmed|recorded|reported|detected|occurred|identified|seen)"
_CAUSE = r"(?:after|due to|following|caused by|because of|from|during|linked to)"


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split()).rstrip(".")


def assess(context: Context) -> str | None:
    """Require a common affirmative event, including in unselected candidates."""
    if not context.logs or not set(context.evidence).difference(context.logs):
        return "insufficient_evidence"
    subject = normalized(context.description)
    if len(subject.split()) < 2 or not re.fullmatch(r"[\w -]+", subject):
        return "unclear_incident"
    event = re.escape(subject)
    causes: set[str] = set()
    for key, body in context.evidence.items():
        text = normalized(body)
        log = key in context.logs
        statement = text if log else text.removeprefix("possible cause: ").strip()
        for value in (subject, statement):
            if _CONTRAST.search(value):
                return "conflicting_evidence"
            if _NEGATIVE.search(value):
                return "negated_evidence"
            if _UNCERTAIN.search(value):
                return "ambiguous_evidence"
        if log:
            if not re.fullmatch(
                rf"(?:{event}(?: (?:was |is )?{_STATUS})?|{_STATUS}:? {event})",
                statement,
            ):
                return "unverified_observation"
        else:
            if not text.startswith("possible cause: "):
                return "insufficient_hypothesis"
            match = re.fullmatch(rf"{event}(?: {_CAUSE} ([\w -]+))?", statement)
            if not match:
                return "unmatched_hypothesis"
            if cause := match.group(1):
                if re.search(
                    r"\b(?:and|then|is|was|are|were|unless|rather|failed to)\b", cause
                ):
                    return "ambiguous_hypothesis"
                causes.add(cause)
    if len(causes) > 1:
        return "competing_hypotheses"
    return None
