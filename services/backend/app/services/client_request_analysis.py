"""Classify client forms and extract an explicitly stated user count."""

import re

USER_COUNT = re.compile(r"\b(\d+)\s+(?:utilisateurs?|personnes?)\b", re.IGNORECASE)
REQUEST_TYPE = re.compile(
    r"\b(?:(?P<devis>devis)|(?P<information>informations?|démonstration|démo))\b",
    re.IGNORECASE,
)


def analyze_request(subject: str, message: str) -> tuple[str, int | None]:
    text = f"{subject}\n{message}"
    intent = REQUEST_TYPE.search(text)
    request_type = intent.lastgroup if intent and intent.lastgroup else "autre"

    match = USER_COUNT.search(text)
    return request_type, int(match.group(1)) if match else None
