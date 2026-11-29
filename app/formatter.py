"""Rule-based cleanup. Used when the AI cleanup is off, unavailable, or misbehaves.

Pure functions over the raw transcript so everything is unit-testable.
"""

import re

from . import config

_PUNCT_COMMANDS = [
    (r"new paragraph", "\n\n"),
    (r"new line", "\n"),
    (r"question mark", "?"),
    (r"exclamation (?:mark|point)", "!"),
    (r"full stop", "."),
    (r"period", "."),
    (r"comma", ","),
    (r"semicolon", ";"),
    (r"colon", ":"),
]


def strip_fillers(text: str) -> str:
    for filler in config.FILLERS:
        text = re.sub(rf"(?i)(?<![\w'])({re.escape(filler)})[,.]?(?!\w)", "", text)
    return text


def apply_scratch_that(text: str) -> str:
    """'scratch that' deletes the sentence (or fragment) before it."""
    pattern = re.compile(r"(?i)[,\s]*\bscratch that\b[.,]?\s*")
    while True:
        m = pattern.search(text)
        if not m:
            return text
        before = text[: m.start()].rstrip()
        after = text[m.end():]
        core = before[:-1] if before and before[-1] in ".?!" else before
        cut = max(core.rfind(p) for p in ".?!\n") if core else -1
        before = before[: cut + 1] if cut != -1 else ""
        text = (before + " " + after).strip()


def apply_spoken_punctuation(text: str) -> str:
    for phrase, char in _PUNCT_COMMANDS:
        text = re.sub(rf"(?i)[\s,]*\b{phrase}\b[.,]?", char, text)
    return text


def scrub_dashes(text: str) -> str:
    """No em or en dashes, ever: they read as machine-written."""
    text = re.sub(r"\s*[—–]\s*", ", ", text)
    return re.sub(r",\s*,", ",", text)


def normalize(text: str) -> str:
    text = re.sub(r"[ \t]+([.,!?;:])", r"\1", text)
    text = re.sub(r"([.,!?;:])(?=[A-Za-z])", r"\1 ", text)
    text = re.sub(r"([.,!?;:]){2,}", r"\1", text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def capitalize_sentences(text: str) -> str:
    return re.sub(
        r"(^|[.?!]\s+|\n)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text
    )


def apply_style(text: str, style: str) -> str:
    if style == "very_casual":
        text = text.lower()
        text = re.sub(r"\bi\b", "i", text)
        return text.rstrip(".")
    return text


def format_transcript(text: str, style: str = "formal") -> str:
    text = strip_fillers(text)
    text = apply_scratch_that(text)
    text = apply_spoken_punctuation(text)
    text = scrub_dashes(text)
    text = normalize(text)
    text = capitalize_sentences(text)
    return apply_style(text, style)


def apply_snippets(text: str, snippets: list) -> str:
    """Replace spoken triggers with their saved text (case and end-punctuation tolerant)."""
    for pair in snippets:
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        trigger, expansion = str(pair[0]).strip(), str(pair[1])
        if not trigger:
            continue
        words = r"[\s,]+".join(re.escape(w) for w in trigger.split())
        pattern = re.compile(rf"(?i)(?<!\w){words}(?!\w)[.!?]?")
        # whole dictation is just the trigger: output only the expansion
        if pattern.fullmatch(text.strip()):
            return expansion
        text = pattern.sub(lambda _m: expansion, text)
    return text
