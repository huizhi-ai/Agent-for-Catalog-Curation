"""Text normalization and numeric evidence. Phrase lists come from the pack."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Sequence
from typing import Any

from opencurator.models import RulePack

_TAG_BREAK = re.compile(r"(?i)<\s*br\s*/?>|</\s*p\s*>|</\s*div\s*>|</\s*li\s*>")
_TAG = re.compile(r"<[^>]+>")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_CLOCK_24 = re.compile(r"(?<!\d)([01]?\d|2[0-3])\s*[:：]\s*([0-5]\d)(?!\d)")
_CLOCK_12 = re.compile(
    r"(?i)(?<!\d)(1[0-2]|0?[1-9])(?:\s*:\s*([0-5]\d))?\s*(a\.?\s*m\.?|p\.?\s*m\.?)(?!\w)"
)
_CLOCK_ZH = re.compile(
    r"(上午|早上|凌晨|中午|下午|晚上|傍晚)?\s*"
    r"(\d{1,2}|[零一二两三四五六七八九十]+)\s*[点时]"
    r"(?:(半)|(\d{1,2}|[零一二两三四五六七八九十]+)\s*分)?"
)
_CN_MEASURE = re.compile(r"([零一二两三四五六七八九十]+)\s*(?:人|小时|张|座|层|分钟)")
_CN_DIGIT = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_ZH_PM = {"下午", "晚上", "傍晚"}


def as_text(value: Any) -> str:
    """Render a catalog value as text for drafting and comparison."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def strip_markup(text: str) -> str:
    """Remove simple HTML tags and unescape entities."""
    cleaned = _TAG_BREAK.sub(" ", text)
    cleaned = _TAG.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    return cleaned.replace("\xa0", " ")


def normalize(text: str, pack: RulePack) -> str:
    """Apply deterministic cleanup. The same input always yields the same output."""
    cleaned = strip_markup(text)
    if pack.toggles.reseller_strip:
        phrases = sorted(
            (phrase for phrase in pack.reseller_claims if phrase), key=len, reverse=True
        )
        for phrase in phrases:
            cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([.!?])(?:\s*[.!?])+", r"\1", cleaned)
    cleaned = re.sub(r"[ ]{2,}", " ", cleaned)
    return cleaned.strip()


def cn_int(text: str) -> int | None:
    """Parse a small Chinese numeral (0-99)."""
    if not text:
        return None
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        if left and left not in _CN_DIGIT:
            return None
        if right and right not in _CN_DIGIT:
            return None
        tens = _CN_DIGIT[left] if left else 1
        ones = _CN_DIGIT[right] if right else 0
        return tens * 10 + ones
    if len(text) == 1 and text in _CN_DIGIT:
        return _CN_DIGIT[text]
    return None


def _to_24(hour: int, afternoon: bool) -> int:
    if afternoon:
        return 12 if hour == 12 else hour + 12
    return 0 if hour == 12 else hour


def _norm_num(raw: str) -> str:
    if "." in raw:
        whole, frac = raw.split(".", 1)
        return f"{int(whole)}.{frac}"
    return str(int(raw))


def number_tokens(text: str | None) -> set[str]:
    """Collect comparable numeric tokens, including equivalent clock hours.

    ``6:00 PM`` and ``18:00`` share tokens, so a 12-hour rewrite is not treated
    as a new fact. Thousands separators are ignored. Leading zeros on integers
    are ignored.
    """
    prepared = _URL.sub(" ", text or "")
    prepared = _THOUSANDS.sub("", prepared)
    found = {_norm_num(match) for match in _NUMBER.findall(prepared)}
    for hour_raw, minute_raw in _CLOCK_24.findall(prepared):
        hour = int(hour_raw)
        minute = int(minute_raw)
        found.add(str(hour))
        found.add(str(minute))
        if 13 <= hour <= 23:
            found.add(str(hour - 12))
        elif hour == 0:
            found.add("12")
    for hour_raw, minute_raw, meridian in _CLOCK_12.findall(prepared):
        hour = int(hour_raw)
        minute = int(minute_raw or 0)
        afternoon = "p" in meridian.lower()
        hour_24 = _to_24(hour, afternoon)
        found.update({str(hour), str(hour_24), str(minute)})
    for prefix, hour_raw, half, minute_raw in _CLOCK_ZH.findall(prepared):
        parsed_hour = int(hour_raw) if hour_raw.isdigit() else cn_int(hour_raw)
        if parsed_hour is None or not 0 <= parsed_hour <= 23:
            continue
        if half:
            minute_value = 30
        elif minute_raw:
            parsed_minute = int(minute_raw) if minute_raw.isdigit() else cn_int(minute_raw)
            minute_value = 0 if parsed_minute is None else parsed_minute
        else:
            minute_value = 0
        found.update({str(parsed_hour), str(minute_value)})
        afternoon = prefix in _ZH_PM and 1 <= parsed_hour <= 11
        noon = prefix == "中午" and 1 <= parsed_hour <= 2
        if afternoon or noon:
            found.add(str(parsed_hour + 12))
        elif prefix in {"凌晨", "晚上"} and parsed_hour == 12:
            found.add("0")
    for numeral in _CN_MEASURE.findall(prepared):
        value = cn_int(numeral)
        if value is not None:
            found.add(str(value))
    return found


def contains_phrase(text: str, phrases: Sequence[str]) -> bool:
    """Return whether any phrase occurs, ignoring case."""
    haystack = text.casefold()
    return any(phrase.casefold() in haystack for phrase in phrases if phrase)


def matching_phrases(text: str, phrases: Sequence[str]) -> list[str]:
    """Return configured phrases that still occur in ``text``."""
    haystack = text.casefold()
    return [phrase for phrase in phrases if phrase and phrase.casefold() in haystack]
