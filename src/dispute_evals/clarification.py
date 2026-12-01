"""Identify explicit independent allegation types without reading labels or transaction IDs."""

import re

from .models import Category

# Narrow English signals are transparent policy heuristics, not a semantic classifier.
# Specific goods nouns keep "my refund never arrived" from becoming nondelivery.
PATTERNS: dict[Category, tuple[str, ...]] = {
    "duplicate": (
        r"\bcharged (?:twice|two times|2x)\b",
        r"\b(?:two|2) charges\b",
        r"\b(?:double[ -]charged|duplicate charg(?:e|es)|dinged 2x)\b",
        r"\b(?:same invoice|same order|same charge)\b.{0,65}\b(?:second time|twice)\b",
    ),
    "unauthorized": (
        r"\b(?:did not|didn't|never) authori[sz]e\b",
        r"\b(?:do not|don't) recogni[sz]e\b",
        r"\b(?:unauthori[sz]ed|unrecogni[sz]ed) (?:charge|purchase|transaction)\b",
        r"\bwithout my (?:permission|authorization)\b",
    ),
    "not_received": (
        r"\b(?:order|parcel|package|goods|item|delivery)\b.{0,45}\b(?:never arrived|not arrived|didn't arrive|did not arrive|not delivered|wasn't delivered|never delivered|still missing|didn't show up)\b",
        r"\b(?:never received|didn't receive|did not receive) (?:my |the )?(?:order|parcel|package|goods|item)\b",
    ),
    "credit_not_processed": (
        r"\b(?:refund|credit)\b.{0,60}\b(?:missing|not posted|never arrived|not arrived|not received|never posted|didn't arrive)\b",
        r"\b(?:missing|unprocessed) (?:refund|credit)\b",
    ),
}


def allegation_signals(story: str) -> set[Category]:
    text = story.casefold().replace("’", "'")
    return {
        category
        for category, patterns in PATTERNS.items()
        if any(re.search(pattern, text) for pattern in patterns)
    }
