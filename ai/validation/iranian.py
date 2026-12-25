"""Iranian plate format registry and validation.

Validation is separate from OCR: it never changes the recognised characters, it only classifies the
normalised text against a registry of known formats and scores how well it fits. Text that matches no
registered format is reported as ``unknown`` (score 0) instead of being "corrected", so newly
introduced formats are never silently rejected — operators review them.

Letter categories follow common Iranian conventions and are informational only. They are part of
the registry configuration and must be verified against current regulations before being used for
any decision.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from ai.validation.normalization import normalize_plate_text, to_persian_digits

STANDARD_LETTER_CATEGORIES: Mapping[str, str] = {
    # personal/private
    **dict.fromkeys("بجدسصطقلمنوهی", "private"),
    "ت": "taxi",
    "ع": "public_transport",
    "الف": "government",
    "پ": "police",
    "ث": "special",
    "ز": "defense",
    "ش": "military",
    "ژ": "disabled",
    "ف": "special",
    "ک": "agricultural",
    "گ": "special",
    "D": "diplomatic",
    "S": "diplomatic_service",
}

Status = Literal["valid", "unknown_letter", "unknown"]


@dataclass(frozen=True, slots=True)
class PlateFormat:
    """A plate layout expressed as a regex over the canonical (normalised) text.

    Named groups become the plate ``parts``. A group named ``letter`` is checked against
    ``letters``; any other character class is the regex's responsibility.
    """

    name: str
    pattern: str
    letters: Mapping[str, str] = field(default_factory=dict)
    enabled: bool = True
    description: str = ""
    _regex: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_regex", re.compile(rf"^(?:{self.pattern})$"))

    def match(self, text: str) -> dict[str, str] | None:
        m = self._regex.match(text)
        return m.groupdict() if m else None


@dataclass(frozen=True, slots=True)
class PlateValidation:
    raw_text: str
    normalized_text: str
    status: Status
    score: float
    """1.0 = known format and letter; 0.5 = known layout, unregistered letter; 0 = no match."""
    format_name: str | None = None
    parts: dict[str, str] = field(default_factory=dict)
    category: str | None = None
    issues: tuple[str, ...] = ()

    @property
    def display_text(self) -> str:
        """Human-readable form with Persian digits, e.g. ``۱۲ ب ۳۴۵ - ۶۷``."""
        if self.format_name == "standard" and self.parts:
            p = self.parts
            return to_persian_digits(f"{p['two']} {p['letter']} {p['three']} - {p['region']}")
        if self.format_name == "motorcycle" and self.parts:
            return to_persian_digits(f"{self.parts['region']} - {self.parts['serial']}")
        return to_persian_digits(self.normalized_text)


def default_registry() -> list[PlateFormat]:
    return [
        PlateFormat(
            name="standard",
            pattern=r"(?P<two>\d{2})(?P<letter>الف|[^\d])(?P<three>\d{3})(?P<region>\d{2})",
            letters=STANDARD_LETTER_CATEGORIES,
            description="Standard car plate: 2 digits, letter, 3 digits, 2-digit region code",
        ),
        PlateFormat(
            name="motorcycle",
            pattern=r"(?P<region>\d{3})(?P<serial>\d{5})",
            description="Motorcycle plate: 3-digit region code and 5-digit serial (8 digits, no letter)",
        ),
    ]


class PlateValidator:
    def __init__(self, formats: Iterable[PlateFormat] | None = None) -> None:
        self.formats = [f for f in (formats if formats is not None else default_registry()) if f.enabled]

    def validate(self, raw_text: str) -> PlateValidation:
        normalized = normalize_plate_text(raw_text)
        issues: list[str] = []
        if not normalized:
            return PlateValidation(raw_text, normalized, "unknown", 0.0, issues=("empty",))

        invalid_chars = sorted({c for c in normalized if not (c.isdigit() or c.isalpha())})
        if invalid_chars:
            issues.append("invalid_characters:" + "".join(invalid_chars))

        for fmt in self.formats:
            parts = fmt.match(normalized)
            if parts is None:
                continue
            letter = parts.get("letter")
            if letter is not None and fmt.letters and letter not in fmt.letters:
                return PlateValidation(
                    raw_text,
                    normalized,
                    "unknown_letter",
                    0.5,
                    fmt.name,
                    parts,
                    None,
                    (*issues, f"unregistered_letter:{letter}"),
                )
            category = fmt.letters.get(letter) if letter is not None else None
            return PlateValidation(
                raw_text, normalized, "valid", 1.0, fmt.name, parts, category, tuple(issues)
            )

        return PlateValidation(raw_text, normalized, "unknown", 0.0, issues=(*issues, "no_matching_format"))
