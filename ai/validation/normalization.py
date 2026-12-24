"""Character normalisation for OCR output.

The canonical form used for storage, search and validation is:
- digits as ASCII ``0-9`` (Persian ``۰-۹`` and Arabic-Indic ``٠-٩`` are mapped),
- Persian letters in their Persian code points (Arabic ``ي``/``ك``/``ى`` → ``ی``/``ک``),
- the government-plate letter written as ``الف``, Latin letters upper-cased,
- no whitespace, separators, tatweel or bidi control characters.

Display formatting (Persian digits, right-to-left layout) is a presentation concern.
"""

from __future__ import annotations

import re
import unicodedata

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_TO_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_LETTER_VARIANTS = str.maketrans(
    {
        "ي": "ی",  # Arabic yeh
        "ى": "ی",  # alef maksura
        "ك": "ک",  # Arabic kaf
        "ة": "ه",
        "ۀ": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
    }
)
# Whitespace, ASCII separators, tatweel, ZWNJ/ZWJ and bidi controls.
_STRIP = re.compile(r"[\s\-_|.,:/\\\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
# A lone alef (or the spelled-out word) stands for the government letter "الف".
_ALEF = re.compile(r"الف|ا")


def normalize_plate_text(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw)
    text = text.translate(_DIGITS).translate(_LETTER_VARIANTS)
    text = _STRIP.sub("", text)
    text = "".join(c.upper() if c.isascii() else c for c in text)  # diplomatic plates use Latin D / S
    return _ALEF.sub("الف", text)


def to_persian_digits(text: str) -> str:
    return text.translate(_TO_PERSIAN_DIGITS)
