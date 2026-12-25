from __future__ import annotations

import pytest

from ai.validation import PlateFormat, PlateValidator, normalize_plate_text, to_persian_digits


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12ب34567", "12ب34567"),
        ("۱۲ب۳۴۵۶۷", "12ب34567"),  # Persian digits
        ("١٢ب٣٤٥٦٧", "12ب34567"),  # Arabic-Indic digits
        ("12 ب 345-67", "12ب34567"),  # separators
        ("12‌ب‏345 | 67", "12ب34567"),  # ZWNJ, RLM, pipe
        ("12ي34567", "12ی34567"),  # Arabic yeh
        ("12ك34567", "12ک34567"),  # Arabic kaf
        ("12ا34567", "12الف34567"),  # lone alef = government letter
        ("12الف34567", "12الف34567"),
        ("12d34567", "12D34567"),  # diplomatic, case-insensitive
        ("", ""),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize_plate_text(raw) == expected


def test_to_persian_digits() -> None:
    assert to_persian_digits("12ب345") == "۱۲ب۳۴۵"


@pytest.fixture
def validator() -> PlateValidator:
    return PlateValidator()


def test_standard_private_plate(validator: PlateValidator) -> None:
    result = validator.validate("۶۴د۸۷۱۱۲")
    assert result.status == "valid"
    assert result.score == 1.0
    assert result.format_name == "standard"
    assert result.parts == {"two": "64", "letter": "د", "three": "871", "region": "12"}
    assert result.category == "private"
    assert result.display_text == "۶۴ د ۸۷۱ - ۱۲"
    assert result.raw_text == "۶۴د۸۷۱۱۲"  # raw OCR output preserved


@pytest.mark.parametrize(
    ("letter", "category"), [("ت", "taxi"), ("ع", "public_transport"), ("الف", "government")]
)
def test_special_letters(validator: PlateValidator, letter: str, category: str) -> None:
    result = validator.validate(f"12{letter}34567")
    assert result.status == "valid"
    assert result.category == category


def test_unregistered_letter_is_flagged_not_rejected(validator: PlateValidator) -> None:
    result = validator.validate("12چ34567")
    assert result.status == "unknown_letter"
    assert result.score == 0.5
    assert result.format_name == "standard"
    assert "unregistered_letter:چ" in result.issues


def test_motorcycle_plate(validator: PlateValidator) -> None:
    result = validator.validate("12345678")
    assert result.status == "valid"
    assert result.format_name == "motorcycle"
    assert result.parts == {"region": "123", "serial": "45678"}


@pytest.mark.parametrize("raw", ["12ب3456", "1ب34567", "ب1234567", "12بب34567", "abc", ""])
def test_unknown_format(validator: PlateValidator, raw: str) -> None:
    result = validator.validate(raw)
    assert result.status == "unknown"
    assert result.score == 0.0
    assert result.format_name is None


def test_invalid_characters_reported(validator: PlateValidator) -> None:
    result = validator.validate("12ب345#67")
    assert result.status == "unknown"
    assert any(issue.startswith("invalid_characters") for issue in result.issues)


def test_registry_is_configurable() -> None:
    future = PlateFormat(name="future", pattern=r"(?P<serial>\d{4})(?P<letter>[A-Z])", letters={"X": "test"})
    validator = PlateValidator([future])
    assert validator.validate("1234X").status == "valid"
    assert validator.validate("12ب34567").status == "unknown"  # standard format not registered here


def test_disabled_format_is_ignored() -> None:
    fmt = PlateFormat(name="moto", pattern=r"\d{8}", enabled=False)
    assert PlateValidator([fmt]).validate("12345678").status == "unknown"
