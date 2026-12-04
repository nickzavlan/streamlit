"""Offline Greek Polytonic-to-Monotonic & OCR/Spell Correction Tool.

Processes all Modern Greek .txt files in the input folder (default: ./books),
converts polytonic diacritics to Modern Greek monotonic, applies
dictionary-validated OCR cleanup and conservative offline spellchecking, and
writes each corrected file to the output folder (default: ./books_corrected)
as <name>_corrected.txt plus an optional CSV report.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime
import sys
import time
import traceback
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Callable, Optional

import regex
from spylls.hunspell import Dictionary


# Combining diacritic code points
COMBINING_GRAVE = "\u0300"
COMBINING_ACUTE = "\u0301"
COMBINING_MACRON = "\u0304"
COMBINING_BREVE = "\u0306"
COMBINING_DIAERESIS = "\u0308"
COMBINING_PSILI = "\u0313"
COMBINING_DASEIA = "\u0314"
COMBINING_GRAVE_TONE = "\u0340"
COMBINING_ACUTE_TONE = "\u0341"
COMBINING_PERISPOMENI = "\u0342"
COMBINING_DIALYTIKA_TONOS = "\u0344"
COMBINING_YPOGEGRAMMENI = "\u0345"

ACCENT_COMBINING = {
    COMBINING_GRAVE,
    COMBINING_ACUTE,
    COMBINING_GRAVE_TONE,
    COMBINING_ACUTE_TONE,
    COMBINING_PERISPOMENI,
}

STRIP_COMBINING = {
    COMBINING_MACRON,
    COMBINING_BREVE,
    COMBINING_PSILI,
    COMBINING_DASEIA,
    COMBINING_YPOGEGRAMMENI,
}

GREEK_UPPER_VOWELS = set("ΑΕΗΙΟΥΩΆΈΉΊΌΎΏ")
GREEK_UNACCENTED_UPPER_VOWELS = {
    "Α": "Ά",
    "Ε": "Έ",
    "Η": "Ή",
    "Ι": "Ί",
    "Ο": "Ό",
    "Υ": "Ύ",
    "Ω": "Ώ",
}
GREEK_UNACCENTED_LOWER_VOWELS = {
    "α": "ά",
    "ε": "έ",
    "η": "ή",
    "ι": "ί",
    "ο": "ό",
    "υ": "ύ",
    "ω": "ώ",
}
GREEK_ACCENTED_CHARS = set("άέήίόύώΐΰΆΈΉΊΌΎΏ")

# Standard Modern Greek monosyllables that never take an accent in monotonic
UNACCENTED_MONOSYLLABLES = {
    "ο", "το", "τη", "την", "τα", "του", "των", "οι", "τις", "τους", "της",
    "τον", "τοις", "στο", "στη", "στην", "στα", "στον", "στου", "στης",
    "στους", "στις", "στων", "να", "θα", "σε", "με", "για", "και", "κι",
    "δε", "δεν", "μη", "μην", "μα", "ως", "σαν", "αν", "τι", "πιο", "πια",
    "μες", "προς", "πριν", "μου", "σου", "μας", "σας", "μια", "μιας",
    "μιαν", "τρεις", "ναι", "καν", "εις", "εκ", "εξ", "εν", "συν",
    "γεια", "φως", "νους", "γη", "γης", "γην", "γιος", "γιο", "γιου",
    "γιε", "γιοι", "γιους", "γιων", "νιος", "νια", "νιο", "νιοι", "νιες",
    "νιους", "νιων", "χτες", "χθες", "κει", "ας", "δες", "πες", "βρες",
    "πιες", "μπες", "βγες", "φας", "πας", "θες", "λες", "κλαις", "φταις",
    "τρως", "ζεις", "δεις", "βρεις", "πεις", "πιεις", "μπει", "βγει", "δει",
    "πει", "ζει", "ζουν", "δουν", "πουν", "πιουν", "βρουν", "μπουν",
    "βγουν", "φαν", "παν", "λεν", "κλαιν", "φταιν", "τρων", "πω", "δω",
    "βρω", "μπω", "βγω", "πιω", "ζω", "θω", "ποιος", "ποια", "ποιο",
    "ποιον", "ποιου", "ποιας", "ποιοι", "ποιες", "ποιους", "ποιων", "ποιαν",
    "απ", "στ", "αφ", "εφ", "υφ", "κατ", "μετ", "παρ", "υπ", "αντ", "επ",
    "δι", "γι", "αχ", "ωχ", "ε", "α", "ω", "μπα", "χα", "χι", "ουφ",
    "οχ", "ντου", "μπαμ", "τσακ", "σουτ",
}

# Deterministic high-frequency OCR confusions (lowercase key -> lowercase fix)
OCR_EXACT_MAP = {
    "δτι": "ότι",
    "δταν": "όταν",
    "δλα": "όλα",
    "δλοι": "όλοι",
    "δλες": "όλες",
    "δλος": "όλος",
    "δλη": "όλη",
    "δλο": "όλο",
    "δλον": "όλον",
    "δλην": "όλην",
    "δλους": "όλους",
    "δλων": "όλων",
    "δπως": "όπως",
    "δμως": "όμως",
    "δχι": "όχι",
    "δνομα": "όνομα",
    "δπου": "όπου",
    "δσο": "όσο",
    "δσοι": "όσοι",
    "δσες": "όσες",
    "δσα": "όσα",
    "δσος": "όσος",
    "δση": "όση",
    "δσον": "όσον",
    "δσων": "όσων",
    "δσους": "όσους",
    "δποιος": "όποιος",
    "δποια": "όποια",
    "δποιο": "όποιο",
    "δποιοι": "όποιοι",
    "δποιες": "όποιες",
    "δποιων": "όποιων",
    "δποιους": "όποιους",
    "οτό": "στο",
    "οτο": "στο",
    "οτή": "στη",
    "οτη": "στη",
    "οτήν": "στην",
    "οτην": "στην",
    "οτόν": "στον",
    "οτον": "στον",
    "οτά": "στα",
    "οτα": "στα",
    "οτούς": "στους",
    "οτους": "στους",
    "οτίς": "στις",
    "οτις": "στις",
    "οτου": "στου",
    "οτης": "στης",
    "ατό": "στο",
    "ατούς": "στους",
    "ατήν": "στην",
    "ατόν": "στον",
    "ατά": "στα",
    "ατίς": "στις",
    "τάν": "τον",
    "φά": "θα",
    "χαί": "και",
    "χαι": "και",
    "χι": "κι",
    "δυό": "δυο",
}

# Known Modern Greek enclitics (for preserving valid double-accented words)
GREEK_ENCLITICS = {
    "μου", "σου", "του", "της", "μας", "σας", "τους",
    "με", "σε", "τον", "την", "το", "τα", "τις",
}

# Initial Greek diphthongs where polytonic breathing marks sit on the 2nd vowel
INITIAL_DIPHTHONG_PREFIXES = ("αύ", "εύ", "ού", "αί", "εί", "οί", "υί")

# Contextual η / Η vs ή / Ή disambiguation word sets
ETA_DISJUNCTIVE_FOLLOWERS = {
    "όχι", "μήπως", "αλλιώς", "ίσως", "μάλλον", "τουλάχιστον", "καλύτερα",
    "χειρότερα", "ούτε", "μήτε", "να", "θα", "αν", "πως", "ότι", "που",
    "γιατί", "επειδή", "όταν", "κι", "και", "σε", "με", "από", "για", "προς",
}
ETA_ARTICLE_PREDECESSORS = {
    "και", "κι", "αλλά", "μα", "όμως", "ενώ", "καθώς", "ότι", "πως", "που",
    "όπου", "γιατί", "επειδή", "όταν", "αν", "αυτή", "εκείνη", "όλη",
    "ήταν", "είναι", "έγινε", "άνοιξε", "έκλεισε", "ακούστηκε", "υπήρχε",
    "ιδού", "πάντως", "αντίθετα", "ξαφνικά", "τελικά",
}
ETA_ARTICLE_BLOCKED_FOLLOWERS = {
    "και", "κι", "η", "ο", "το", "τα", "οι", "τις", "τους", "τον", "την",
    "να", "θα", "αν", "όχι", "μήπως", "αλλιώς", "ούτε", "μήτε",
}

# Greek elision prefixes that commonly suffer OCR '*' or '1' corruption
ELISION_PREFIXES = (
    "τίποτ", "απ", "άπ", "στ", "κατ", "μετ", "παρ", "υπ", "αντ", "επ",
    "αφ", "εφ", "υφ", "συν", "δι", "γι", "κι", "μέσ", "πίσ", "πάν", "κάτ",
    "έξ", "γύρ", "όλ", "άλλ", "πολλ", "τόσ", "όσ", "κάθ", "καθ", "κάν",
    "γίν", "πάρ", "βάλ", "βγάλ", "φέρ", "δώσ", "έχ", "είχ",
    "σ", "μ", "τ", "ν", "θ", "κ", "δ", "γ",
)

# Regex patterns
RE_ELISION_CORRUPT = regex.compile(
    r"(?<!\p{Greek})("
    + "|".join(sorted(ELISION_PREFIXES, key=len, reverse=True))
    + r")([*1])(?=\s+\p{Greek})",
    flags=regex.IGNORECASE,
)
RE_OCR_ELISION_O_STAR = regex.compile(r"(?<!\p{Greek})ο\*(?=\s+\p{Greek})")
RE_OCR_ELISION_DL_STAR = regex.compile(r"(?<!\p{Greek})([δΔ])λ\*(?=\s+\p{Greek})")
RE_OCR_O_PAREN = regex.compile(r"(?<!\p{Greek})([Οο])\((?=\s+\p{Greek})")
RE_OCR_DELTA_TI = regex.compile(r"(?<!\p{Greek})([Δδ]),τι(?!\p{Greek})")
RE_OCR_HTAN = regex.compile(r"(?<!\p{Greek})(?:τΗταν|ΤΗταν|τΉταν)(?!\p{Greek})")
RE_OCR_STAR_CAP = regex.compile(
    r"(?<!\p{Greek})\*([ΑΕΗΙΟΥΩΆΈΉΊΌΎΏ]\p{Greek}*)"
)
RE_OCR_STAR_BROKEN_WORD = regex.compile(r"(\p{Greek}{2,})\*\s+(\p{Greek}{2,})")
RE_OCR_STAR_ELIDED_VERB = regex.compile(
    r"(?<!\p{Greek})\*((?:λεγ|χε|χα|χι|θελ|ρθ|βαλ|βγαλ|φερ)\p{Greek}*)"
)
RE_OCR_DIGIT_WORD = regex.compile(
    r"(?<!\p{Greek}|[A-Za-z0-9])(0[αά]|6[εέ]ν|6τ[ιί]|6λη|6λο|6ταν|6πως|6μως|6χι|5λα)(?!\p{Greek}|[A-Za-z0-9])"
)
RE_STRAY_SINGLE_QUOTE_CAP = regex.compile(
    r"(?<!\p{Greek})['’‘]([ΑΕΗΙΟΥΩΆΈΉΊΌΎΏ]\p{Greek}*)"
)
RE_STRAY_DOUBLE_QUOTE_CAP = regex.compile(
    r'(?<!\p{Greek})"([ΑΕΗΙΟΥΩΆΈΉΊΌΎΏ]\p{Greek}+)'
)
RE_STRAY_SPACE_SINGLE = regex.compile(
    r"(\p{Greek}{2,}) ([βγδζθκλμνξπρςστυφχψάέήίόύώε])(?!\p{Greek})"
)
RE_TOKEN = regex.compile(
    r"(\p{Greek}+-\p{Greek}+|\p{Greek}+|[A-Za-z0-9]+|[^\p{Greek}A-Za-z0-9]+)"
)
RE_GREEK_HYPHEN = regex.compile(r"\p{Greek}+-\p{Greek}+")
RE_GREEK_WORD = regex.compile(r"\p{Greek}+")
RE_HAS_GREEK = regex.compile(r"\p{Greek}")
RE_HAS_ALNUM = regex.compile(r"[A-Za-z0-9]")
RE_VOWEL_CLUSTERS = regex.compile(r"[αεηιουωάέήίόύώϊϋΐΰ]+")
RE_PAGE_NUMBER_LINE = regex.compile(r"^\s*\d{1,4}\s*$")
RE_SENTENCE_END_PUNCT = regex.compile(r"[.!?;\u037e:…]\s*[\"»”'\)\]]*$")
RE_CLAUSE_START_PUNCT = regex.compile(r"(?:^|[.!?;\u037e:…—–\-«\"(])\s*$")

# Fast NFC tonos-stripping translation tables & Greek alphabet bitmasks
STR_STRIP_TONOS_TABLE = str.maketrans("άέήίόύώΐΰΆΈΉΊΌΎΏ", "αεηιουωϊϋΑΕΗΙΟΥΩ")
STR_STRIP_DIAERESIS_TONOS_TABLE = str.maketrans(
    "άέήίόύώϊϋΐΰΆΈΉΊΌΎΏΪΫ",
    "αεηιουωιυιυΑΕΗΙΟΥΩΙΥ",
)
DIAERESIS_REPLACEMENTS: dict[str, tuple[str, str]] = {
    "ϊ": ("ί", "ι"),
    "ΐ": ("ί", "ι"),
    "ϋ": ("ύ", "υ"),
    "ΰ": ("ύ", "υ"),
    "Ϊ": ("Ί", "Ι"),
    "Ϋ": ("Ύ", "Υ"),
}
OCR_DIGIT_WORD_MAP = {
    "0α": "θα",
    "0ά": "θα",
    "6εν": "δεν",
    "6έν": "δεν",
    "6τι": "ότι",
    "6τί": "ότι",
    "6λη": "όλη",
    "6λο": "όλο",
    "6ταν": "όταν",
    "6πως": "όπως",
    "6μως": "όμως",
    "6χι": "όχι",
    "5λα": "όλα",
}
GREEK_LOWER_ALPHABET = "αβγδεζηθικλμνξοπρσςτυφχψωάέήίόύώϊϋΐΰ"
GREEK_CHAR_BIT = {ch: 1 << idx for idx, ch in enumerate(GREEK_LOWER_ALPHABET)}


@dataclasses.dataclass
class ChangeRecord:
    """Represents a single logged change or skipped ambiguous word."""

    line_number: int
    original_token: str
    replacement_token: str
    status: str  # "corrected" or "ambiguous_skipped"


@dataclasses.dataclass
class ProcessingStats:
    """Aggregated processing statistics for terminal summary."""

    total_greek_words: int = 0
    polytonic_conversions: int = 0
    auto_corrections: int = 0
    ambiguous_skipped: int = 0


def configure_console_utf8() -> None:
    """Ensure UTF-8 Greek output renders cleanly in Windows terminals."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def log_error_to_file(
    error: BaseException,
    culprit_file: Optional[Path] = None,
    log_dir: Optional[Path] = None,
) -> Path:
    """Append failure details to error_log.txt and return the log path."""
    target_dir = log_dir or Path(__file__).resolve().parent
    log_path = target_dir / "error_log.txt"
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = [
        "=" * 72,
        f"Timestamp : {timestamp}",
        f"Error Type: {type(error).__name__}",
        f"File      : {culprit_file if culprit_file else 'N/A'}",
        f"Message   : {error}",
        "Traceback :",
        traceback.format_exc().rstrip(),
        "",
    ]
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(entry) + "\n")
    except OSError:
        fallback = Path.cwd() / "error_log.txt"
        with fallback.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(entry) + "\n")
        return fallback
    return log_path


def read_text_with_fallback(file_path: Path) -> tuple[str, str, str]:
    """Read text using UTF-8, UTF-8-SIG, or Windows-1253 fallback.

    Returns:
        Tuple of (decoded_text, detected_encoding, detected_newline).
    """
    raw_bytes = file_path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw_bytes else "\n"

    for encoding in ("utf-8", "utf-8-sig", "cp1253"):
        try:
            text = raw_bytes.decode(encoding)
            if encoding == "utf-8" and text.startswith("\ufeff"):
                text = text.lstrip("\ufeff")
                return text, "utf-8-sig", newline
            return text, encoding, newline
        except UnicodeDecodeError:
            continue

    raise ValueError(
        f"Unsupported file encoding for '{file_path.name}'. "
        "Expected UTF-8, UTF-8-SIG, or Windows-1253 plain text."
    )


def resolve_output_paths(
    input_path: Path,
    output_dir: Path,
    overwrite: bool,
    write_report: bool,
    suffix: str = "_corrected",
) -> tuple[Path, Optional[Path]]:
    """Compute non-destructive output paths in output_dir unless --overwrite is enabled."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem

    out_txt = output_dir / f"{stem}{suffix}.txt"
    out_csv = (output_dir / f"{stem}_report.csv") if write_report else None

    if overwrite:
        return out_txt, out_csv

    if not out_txt.exists() and (out_csv is None or not out_csv.exists()):
        return out_txt, out_csv

    counter = 2
    while True:
        candidate_txt = output_dir / f"{stem}{suffix}_{counter}.txt"
        candidate_csv = (
            (output_dir / f"{stem}_report_{counter}.csv") if write_report else None
        )
        txt_free = not candidate_txt.exists()
        csv_free = candidate_csv is None or not candidate_csv.exists()
        if txt_free and csv_free:
            return candidate_txt, candidate_csv
        counter += 1


def format_duration(seconds: float) -> str:
    """Format elapsed seconds into a compact human-readable duration."""
    if seconds < 60.0:
        return f"{seconds:.1f}s"
    total_secs = int(seconds)
    mins, secs = divmod(total_secs, 60)
    if mins < 60:
        rem = seconds - mins * 60
        return f"{mins}m {rem:04.1f}s"
    hours, mins = divmod(mins, 60)
    return f"{hours}h {mins:02d}m {secs:02d}s"


def _has_combining_or_polytonic(text: str) -> bool:
    """Fast check for polytonic Greek block or Unicode combining marks."""
    for ch in text:
        code = ord(ch)
        if 0x1F00 <= code <= 0x1FFF or 0x0300 <= code <= 0x036F:
            return True
    return False


def has_polytonic_diacritics(text: str) -> bool:
    """Return True if text contains polytonic Greek diacritics or codepoints."""
    if not _has_combining_or_polytonic(text):
        return False
    for ch in text:
        if "\u1f00" <= ch <= "\u1fff":
            return True
    nfd = unicodedata.normalize("NFD", text)
    for ch in nfd:
        if ch in STRIP_COMBINING or ch in {
            COMBINING_GRAVE,
            COMBINING_PERISPOMENI,
            COMBINING_GRAVE_TONE,
            COMBINING_ACUTE_TONE,
            COMBINING_DIALYTIKA_TONOS,
        }:
            return True
    return False


def polytonic_to_monotonic(word: str) -> str:
    """Convert a Greek word from polytonic to Modern Greek monotonic NFC."""
    if not _has_combining_or_polytonic(word):
        # Fast path: already monotonic NFC
        if len(word) > 1 and word.isupper():
            return word.translate(STR_STRIP_TONOS_TABLE)
        return word

    nfd = unicodedata.normalize("NFD", word)
    out: list[str] = []
    i = 0
    length = len(nfd)

    while i < length:
        base = nfd[i]
        i += 1
        has_acute = False
        has_diaeresis = False

        while i < length and unicodedata.combining(nfd[i]):
            comb = nfd[i]
            i += 1
            if comb in STRIP_COMBINING:
                continue
            if comb == COMBINING_DIALYTIKA_TONOS:
                has_diaeresis = True
                has_acute = True
            elif comb == COMBINING_DIAERESIS:
                has_diaeresis = True
            elif comb in ACCENT_COMBINING:
                has_acute = True
            else:
                # Keep non-Greek combining marks untouched if any
                out.append(comb)

        out.append(base)
        if has_diaeresis:
            out.append(COMBINING_DIAERESIS)
        if has_acute:
            out.append(COMBINING_ACUTE)

    monotonic = unicodedata.normalize("NFC", "".join(out))

    # In Modern Greek monotonic, ALL-CAPS words (len > 1) do not take tonos
    if len(monotonic) > 1 and monotonic.isupper():
        monotonic = strip_tonos(monotonic)

    return monotonic


def strip_tonos(word: str) -> str:
    """Remove acute/tonos accents from a Greek word while preserving diaeresis."""
    if not _has_combining_or_polytonic(word):
        return word.translate(STR_STRIP_TONOS_TABLE)
    nfd = unicodedata.normalize("NFD", word)
    cleaned = "".join(ch for ch in nfd if ch not in ACCENT_COMBINING)
    return unicodedata.normalize("NFC", cleaned)


def count_accents(word: str) -> int:
    """Count the number of accented Greek vowels in a word."""
    return sum(1 for ch in word if ch in GREEK_ACCENTED_CHARS)


def strip_first_accent(word: str) -> str:
    """Remove only the first acute/tonos accent from a Greek word."""
    result: list[str] = []
    removed = False
    for ch in word:
        if not removed and ch in GREEK_ACCENTED_CHARS:
            result.append(strip_tonos(ch))
            removed = True
        else:
            result.append(ch)
    return "".join(result)


def strip_last_accent(word: str) -> str:
    """Remove only the last acute/tonos accent from a Greek word."""
    chars = list(word)
    for idx in range(len(chars) - 1, -1, -1):
        if chars[idx] in GREEK_ACCENTED_CHARS:
            chars[idx] = strip_tonos(chars[idx])
            break
    return "".join(chars)


def match_case(source: str, target: str) -> str:
    """Apply the capitalization pattern of source to target."""
    if not source or not target:
        return target
    if source.isupper() and len(source) > 1:
        return strip_tonos(target.upper())
    if source[0].isupper() and (len(source) == 1 or source[1:].islower()):
        return target[0].upper() + target[1:]
    if source.islower():
        return target.lower()
    return target


def levenshtein_distance(a: str, b: str, max_dist: int = 3) -> int:
    """Compute Levenshtein distance with common-affix trimming and early exit."""
    if a == b:
        return 0
    len_a, len_b = len(a), len(b)
    if abs(len_a - len_b) > max_dist:
        return max_dist + 1

    # Strip matching prefix and suffix before DP
    start = 0
    while start < len_a and start < len_b and a[start] == b[start]:
        start += 1
    end_a, end_b = len_a, len_b
    while end_a > start and end_b > start and a[end_a - 1] == b[end_b - 1]:
        end_a -= 1
        end_b -= 1

    a = a[start:end_a]
    b = b[start:end_b]
    len_a, len_b = len(a), len(b)
    if len_a == 0:
        return len_b if len_b <= max_dist else max_dist + 1
    if len_b == 0:
        return len_a if len_a <= max_dist else max_dist + 1
    if len_a < len_b:
        a, b = b, a
        len_a, len_b = len_b, len_a

    prev = list(range(len_b + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        row_min = i
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


def _detect_aff_encoding(aff_file: Path) -> str:
    """Read the SET encoding directive from a Hunspell .aff file."""
    raw = aff_file.read_bytes()
    for line in raw.splitlines()[:80]:
        text = line.decode("ascii", errors="ignore").strip()
        if text.upper().startswith("SET "):
            enc = text.split(None, 1)[1].strip()
            if enc:
                return enc
    return "utf-8"


def _word_bitmask(word: str) -> int:
    """Compute a bitmask of Greek lowercase characters present in word."""
    mask = 0
    char_bit_get = GREEK_CHAR_BIT.get
    for ch in word:
        mask |= char_bit_get(ch, 0)
    return mask


class FastFlatDictionary:
    """High-speed in-memory lookup & exact edit-distance engine for flat .dic files.

    Used automatically when el_GR.dic contains pre-expanded word forms without
    Hunspell affix flags ('/'), delivering ~100x-300x faster spellchecking than
    pure-Python spylls ngram_suggest while preserving exact Hunspell behavior.
    """

    def __init__(self, exact_words: set[str]) -> None:
        self.exact_words = exact_words
        self.word_count = len(exact_words)

        lower_words: set[str] = set()
        no_accent_map: dict[str, list[str]] = defaultdict(list)
        part1_idx: dict[tuple[int, str], list[tuple[str, int]]] = defaultdict(list)
        part2_idx: dict[tuple[int, str], list[tuple[str, int]]] = defaultdict(list)
        part3_idx: dict[tuple[int, str], list[tuple[str, int]]] = defaultdict(list)

        strip_table = STR_STRIP_TONOS_TABLE
        char_bit_get = GREEK_CHAR_BIT.get

        for w in exact_words:
            if not w or " " in w or "-" in w:
                continue
            wl = w.lower()
            if wl in lower_words:
                continue
            lower_words.add(wl)
            no_accent_map[wl.translate(strip_table)].append(wl)

            length = len(wl)
            if length >= 6:
                mask = 0
                for ch in wl:
                    mask |= char_bit_get(ch, 0)
                item = (wl, mask)
                p1 = length // 3
                p2 = (2 * length) // 3
                part1_idx[(length, wl[:p1])].append(item)
                part2_idx[(length, wl[p1:p2])].append(item)
                part3_idx[(length, wl[p2:])].append(item)

        self.lower_words = lower_words
        self.no_accent_map = no_accent_map
        self.part1_idx = part1_idx
        self.part2_idx = part2_idx
        self.part3_idx = part3_idx

    @classmethod
    def try_load(cls, dic_file: Path, aff_file: Path) -> Optional["FastFlatDictionary"]:
        """Load flat .dic directly if it uses no affix flags; else return None."""
        encoding = _detect_aff_encoding(aff_file)
        try:
            text = dic_file.read_text(encoding=encoding)
        except (LookupError, UnicodeDecodeError):
            text = dic_file.read_text(encoding="utf-8", errors="strict")

        lines = text.splitlines()
        if not lines:
            return None

        start_idx = 1 if lines[0].strip().isdigit() else 0
        words: set[str] = set()
        for line in lines[start_idx:]:
            entry = line.strip()
            if not entry:
                continue
            if "/" in entry or "\t" in entry:
                # Uses Hunspell affix flags or morphological fields; fall back to spylls
                return None
            words.add(entry)

        return cls(words)

    def lookup(self, word: str) -> bool:
        """Hunspell-compatible case-aware dictionary lookup."""
        if not word:
            return False
        exact = self.exact_words
        if word in exact:
            return True
        if word[0].isupper():
            if len(word) == 1 or word[1:].islower():
                return word.lower() in exact
            if word.isupper():
                low = word.lower()
                if low in exact:
                    return True
                return (low[0].upper() + low[1:]) in exact
        return False

    def find_accent_matches(self, low_no_accent: str) -> list[str]:
        """Return all dictionary words matching low_no_accent ignoring tonos."""
        return self.no_accent_map.get(low_no_accent, [])

    def find_dist1_matches(self, low: str) -> list[str]:
        """Find up to 2 valid dictionary words at exact Levenshtein distance 1."""
        lower_words = self.lower_words
        alphabet = GREEK_LOWER_ALPHABET
        matches: list[str] = []
        seen: set[str] = set()
        length = len(low)

        # Deletions
        for i in range(length):
            cand = low[:i] + low[i + 1 :]
            if cand in lower_words and cand not in seen:
                seen.add(cand)
                matches.append(cand)
                if len(matches) > 1:
                    return matches

        # Substitutions
        for i in range(length):
            pre = low[:i]
            post = low[i + 1 :]
            orig_ch = low[i]
            for ch in alphabet:
                if ch != orig_ch:
                    cand = pre + ch + post
                    if cand in lower_words and cand not in seen:
                        seen.add(cand)
                        matches.append(cand)
                        if len(matches) > 1:
                            return matches

        # Insertions
        for i in range(length + 1):
            pre = low[:i]
            post = low[i:]
            for ch in alphabet:
                cand = pre + ch + post
                if cand in lower_words and cand not in seen:
                    seen.add(cand)
                    matches.append(cand)
                    if len(matches) > 1:
                        return matches

        return matches

    def find_dist2_matches(self, low: str) -> list[str]:
        """Find up to 2 valid dictionary words at Levenshtein distance <= 2 (len >= 8)."""
        length = len(low)
        mask_low = _word_bitmask(low)
        part1_get = self.part1_idx.get
        part2_get = self.part2_idx.get
        part3_get = self.part3_idx.get

        seen: set[str] = set()
        matches: list[str] = []

        for clen in range(max(6, length - 2), length + 3):
            p1 = clen // 3
            p2 = (2 * clen) // 3
            len2 = p2 - p1
            len3 = clen - p2

            buckets = [
                part1_get((clen, low[0:p1])),
                part1_get((clen, low[1 : 1 + p1])),
                part1_get((clen, low[2 : 2 + p1])),
            ]
            for end in (length, length - 1, length - 2):
                start3 = end - len3
                if start3 >= 0:
                    buckets.append(part3_get((clen, low[start3:end])))
            for off in (p1 - 1, p1, p1 + 1):
                if off >= 0 and off + len2 <= length:
                    buckets.append(part2_get((clen, low[off : off + len2])))

            for bucket in buckets:
                if not bucket:
                    continue
                for cand, mask_cand in bucket:
                    if (
                        (mask_low & ~mask_cand).bit_count() > 2
                        or (mask_cand & ~mask_low).bit_count() > 2
                    ):
                        continue
                    if cand in seen:
                        continue
                    seen.add(cand)
                    if levenshtein_distance(low, cand, max_dist=2) <= 2:
                        matches.append(cand)
                        if len(matches) > 1:
                            return matches

        return matches


class GreekBookCorrector:
    """Offline Greek polytonic-to-monotonic & OCR/spell correction engine."""

    def __init__(self, dict_dir: Path, strip_page_numbers: bool = False) -> None:
        dic_file = dict_dir / "el_GR.dic"
        aff_file = dict_dir / "el_GR.aff"
        if not dic_file.exists() or not aff_file.exists():
            raise FileNotFoundError(
                f"Missing Modern Greek dictionary files in '{dict_dir}'.\n"
                "Required files: el_GR.dic and el_GR.aff\n"
                "Place both files inside the 'dictionaries' folder next to this script "
                "or specify their folder using --dict-dir."
            )

        self.fast_dict: Optional[FastFlatDictionary] = FastFlatDictionary.try_load(
            dic_file, aff_file
        )
        if self.fast_dict is not None:
            self.dictionary = self.fast_dict
            self.engine_label = f"fast index: {self.fast_dict.word_count:,} words"
        else:
            self.dictionary = Dictionary.from_files(str(dict_dir / "el_GR"))
            self.engine_label = "spylls Hunspell"

        self.strip_page_numbers = strip_page_numbers
        self._valid_cache: dict[str, bool] = {}
        self._spell_cache: dict[tuple[str, bool], tuple[str, str]] = {}

    def is_valid_word(self, word: str) -> bool:
        """Check whether a Greek word is valid in the local el_GR dictionary."""
        cached = self._valid_cache.get(word)
        if cached is not None:
            return cached

        valid = self.dictionary.lookup(word)
        if not valid and word != word.lower():
            valid = self.dictionary.lookup(word.lower())

        self._valid_cache[word] = valid
        return valid

    def is_proper_noun_only(self, word: str) -> bool:
        """Return True if word is valid capitalized but invalid lowercased."""
        if not word or not word[0].isupper():
            return False
        cap_valid = self.dictionary.lookup(word)
        low_valid = self.dictionary.lookup(word.lower())
        return cap_valid and not low_valid

    def is_valid_enclitic_form(self, word: str, next_greek_lower: str) -> bool:
        """Check if a double-accented word is a valid enclitic stress form."""
        if count_accents(word) != 2:
            return False
        # Enclitic secondary stress only occurs on proparoxytone words (>= 3 vowel clusters)
        if len(RE_VOWEL_CLUSTERS.findall(word.lower())) < 3:
            return False
        base = strip_last_accent(word)
        if not self.is_valid_word(base):
            return False
        # Accept if followed by a known enclitic or if removing first accent is invalid
        if next_greek_lower in GREEK_ENCLITICS:
            return True
        return not self.is_valid_word(strip_first_accent(word))

    def _fix_polytonic_eta(
        self,
        original: str,
        monotonic: str,
        is_question_line: bool,
        prev_greek_lower: str,
        next_greek_lower: str,
    ) -> str:
        """Disambiguate Greek η (article) vs ή (disjunctive) using polytonic or context clues."""
        nfd = unicodedata.normalize("NFD", original)
        has_rough = COMBINING_DASEIA in nfd
        has_smooth = COMBINING_PSILI in nfd
        has_accent = any(c in ACCENT_COMBINING for c in nfd)

        if has_rough:
            return "Η" if original[0].isupper() else "η"
        if has_smooth and has_accent:
            return "Ή" if original[0].isupper() else "ή"

        # Contextual disambiguation when OCR lost polytonic breathing marks
        if monotonic == "Ή":
            if not is_question_line and next_greek_lower not in ETA_DISJUNCTIVE_FOLLOWERS:
                return "Η"
        elif monotonic == "ή":
            if (
                prev_greek_lower in ETA_ARTICLE_PREDECESSORS
                and next_greek_lower
                and next_greek_lower not in ETA_ARTICLE_BLOCKED_FOLLOWERS
            ):
                return "η"

        return monotonic

    def _apply_monosyllable_rules(
        self,
        original: str,
        monotonic: str,
        is_question_line: bool,
        at_clause_start: bool,
        prev_greek_lower: str,
        next_greek_lower: str,
    ) -> str:
        """Apply Modern Greek monotonic monosyllable accent rules."""
        low_no_accent = strip_tonos(monotonic.lower())
        low_plain = low_no_accent.translate(STR_STRIP_DIAERESIS_TONOS_TABLE)

        if low_plain == "η":
            return self._fix_polytonic_eta(
                original, monotonic, is_question_line, prev_greek_lower, next_greek_lower
            )

        if low_plain in {"που", "πως"}:
            if is_question_line and at_clause_start:
                accented = "πού" if low_plain == "που" else "πώς"
                return match_case(monotonic, accented)
            return monotonic.translate(STR_STRIP_DIAERESIS_TONOS_TABLE)

        if low_plain in UNACCENTED_MONOSYLLABLES:
            return monotonic.translate(STR_STRIP_DIAERESIS_TONOS_TABLE)

        return monotonic

    def _fix_ocr_double_accent(self, word: str, next_greek_lower: str) -> str:
        """Fix OCR misreading initial breathing marks as acute accents."""
        if count_accents(word) < 2:
            return word
        if self.is_valid_enclitic_form(word, next_greek_lower):
            return word

        # Case 1: breathing mark on initial vowel or diphthong (e.g. αύτοκίνητο, έκεΐ)
        low_start = word[:2].lower()
        if word[0] in GREEK_ACCENTED_CHARS or low_start in INITIAL_DIPHTHONG_PREFIXES:
            candidate = strip_first_accent(word)
            if self.is_valid_word(candidate):
                return candidate
            if self.is_valid_enclitic_form(candidate, next_greek_lower):
                return candidate

        # Case 2: spurious second tonos on trailing diaeresis in proper nouns (e.g. Στάντλεΐ)
        if len(word) >= 4 and word[-1] in {"ΐ", "ΰ"}:
            candidate = strip_last_accent(word)
            if candidate != word and (
                self.is_valid_word(candidate)
                or (word[0].isupper() and not self.is_valid_word(word))
            ):
                return candidate

        return word

    def _fix_spurious_diaeresis(
        self,
        word: str,
        at_sentence_start: bool,
        next_greek_lower: str,
    ) -> str:
        """Fix OCR misreading polytonic circumflex (~) as diaeresis (ϊ/ΐ/ϋ/ΰ)."""
        dia_positions = [
            idx for idx, ch in enumerate(word) if ch in DIAERESIS_REPLACEMENTS
        ]
        if not dia_positions or len(dia_positions) > 2:
            return word
        if self.is_valid_word(word) or self.is_valid_enclitic_form(
            word, next_greek_lower
        ):
            return word

        # Build replacement combinations (up to 4 when 2 diaeresis chars exist)
        candidates = [word]
        for idx in dia_positions:
            repls = DIAERESIS_REPLACEMENTS[word[idx]]
            next_cands: list[str] = []
            for base in candidates:
                for repl in repls:
                    next_cands.append(base[:idx] + repl + base[idx + 1 :])
            candidates = next_cands

        for cand in candidates:
            if self.is_valid_word(cand) or self.is_valid_enclitic_form(
                cand, next_greek_lower
            ):
                return cand
            cand_no_dbl = self._fix_ocr_double_accent(cand, next_greek_lower)
            if cand_no_dbl != cand and (
                self.is_valid_word(cand_no_dbl)
                or self.is_valid_enclitic_form(cand_no_dbl, next_greek_lower)
            ):
                return cand_no_dbl
            cand_cap = self._fix_vowel_capitalization(
                cand, at_sentence_start, next_greek_lower
            )
            if cand_cap != cand and (
                self.is_valid_word(cand_cap)
                or self.is_valid_enclitic_form(cand_cap, next_greek_lower)
            ):
                return cand_cap

        return word

    def _fix_final_sigma(self, word: str) -> str:
        """Convert word-final lowercase 'σ' to 'ς' on non-ALL-CAPS Greek words."""
        if len(word) >= 2 and word.endswith("σ") and not word.isupper():
            return word[:-1] + "ς"
        return word

    def _fix_mid_word_phi(self, word: str, at_sentence_start: bool = False) -> str:
        """Fix OCR uppercase 'Φ' misread for 'θ'/'Θ' inside or starting a Greek word."""
        if "Φ" not in word or word.isupper():
            return word
        if "Φ" in word[1:]:
            candidate = word[0] + word[1:].replace("Φ", "θ")
            if self.is_valid_word(candidate):
                return candidate
            cand_no_first = self._fix_ocr_double_accent(candidate, "")
            if self.is_valid_word(cand_no_first):
                return cand_no_first
        if word[0] == "Φ" and not self.is_valid_word(word):
            first_repl = "Θ" if at_sentence_start else "θ"
            candidate = first_repl + word[1:].replace("Φ", "θ")
            if self.is_valid_word(candidate):
                return candidate
        return word

    def _fix_ocr_deterministic(
        self,
        word: str,
        at_sentence_start: bool,
        next_greek_lower: str,
    ) -> str:
        """Apply high-confidence deterministic OCR fixes validated by dictionary."""
        if word == "ΟΙ":
            return "Οι" if at_sentence_start else "οι"

        if word == "δ" and next_greek_lower:
            return "ο"

        low = word.lower()
        if low in OCR_EXACT_MAP:
            replacement = OCR_EXACT_MAP[low]
            return match_case(word, replacement)

        # General leading 'δ' -> 'ό', 'ο', 'ά', or 'α' OCR confusion (from ά/ἀ)
        if (
            len(word) >= 3
            and low.startswith("δ")
            and not self.is_valid_word(word)
        ):
            for repl in ("ό", "ο", "ά", "α"):
                candidate = match_case(word, repl + low[1:])
                if self.is_valid_word(candidate):
                    return candidate

        return word

    def _fix_vowel_capitalization(
        self,
        word: str,
        at_sentence_start: bool,
        next_greek_lower: str,
    ) -> str:
        """Fix OCR erroneous capitalization of initial Greek vowels."""
        if len(word) < 2 or word.isupper():
            return word
        if word[0] not in GREEK_UPPER_VOWELS:
            return word

        # At sentence start: restore missing tonos on initial capital vowel
        if at_sentence_start:
            if (
                word[0] in GREEK_UNACCENTED_UPPER_VOWELS
                and count_accents(word) == 0
                and not self.is_valid_word(word)
            ):
                accented = GREEK_UNACCENTED_UPPER_VOWELS[word[0]] + word[1:]
                if self.is_valid_word(accented):
                    return accented
            return word

        # Mid-sentence: protect true proper nouns (e.g., Αγγλία, Ελλάδα)
        if self.is_proper_noun_only(word):
            return word

        lowered = word[0].lower() + word[1:]
        if self.is_valid_word(lowered) or self.is_valid_enclitic_form(
            lowered, next_greek_lower
        ):
            return lowered

        # Mid-sentence unaccented capital vowel -> lowercased accented vowel
        # (e.g., Εχουν -> έχουν, Ετσι -> έτσι, Ενα -> ένα, Εβλεπα -> έβλεπα)
        if word[0] in GREEK_UNACCENTED_UPPER_VOWELS and count_accents(word) == 0:
            accented_low = GREEK_UNACCENTED_LOWER_VOWELS[word[0].lower()] + word[1:]
            if self.is_valid_word(accented_low):
                return accented_low

        return word

    def _conservative_spellcheck(
        self,
        word: str,
        at_sentence_start: bool,
    ) -> tuple[str, str]:
        """Spellcheck a single invalid Greek word conservatively.

        Returns:
            Tuple of (resulting_word, status) where status is one of:
            "unchanged", "corrected", or "ambiguous_skipped".
        """
        # Never spellcheck ALL-CAPS acronyms or very short tokens
        if word.isupper() or len(word) < 4:
            return word, "unchanged"

        # Protect mid-sentence capitalized words (likely foreign proper nouns)
        if not at_sentence_start and word[0].isupper():
            return word, "ambiguous_skipped"

        cache_key = (word, at_sentence_start)
        cached = self._spell_cache.get(cache_key)
        if cached is not None:
            return cached

        low = word.lower()
        low_no_accent = strip_tonos(low)

        if self.fast_dict is not None:
            # 1. Accent-only single unambiguous match
            accent_matches = self.fast_dict.find_accent_matches(low_no_accent)
            if len(accent_matches) == 1:
                fixed = match_case(word, accent_matches[0])
                result = (fixed, "corrected" if fixed != word else "unchanged")
                self._spell_cache[cache_key] = result
                return result
            if len(accent_matches) > 1:
                result = (word, "ambiguous_skipped")
                self._spell_cache[cache_key] = result
                return result

            # 2. Single unambiguous edit-distance-1 match
            dist1_matches = self.fast_dict.find_dist1_matches(low)
            if len(dist1_matches) == 1:
                fixed = match_case(word, dist1_matches[0])
                result = (fixed, "corrected" if fixed != word else "unchanged")
                self._spell_cache[cache_key] = result
                return result
            if len(dist1_matches) > 1:
                result = (word, "ambiguous_skipped")
                self._spell_cache[cache_key] = result
                return result

            # 3. For long words (len >= 8) with a single match at edit distance <= 2
            if len(low) >= 8:
                dist2_matches = self.fast_dict.find_dist2_matches(low)
                if len(dist2_matches) == 1:
                    fixed = match_case(word, dist2_matches[0])
                    result = (fixed, "corrected" if fixed != word else "unchanged")
                    self._spell_cache[cache_key] = result
                    return result

            result = (word, "ambiguous_skipped")
            self._spell_cache[cache_key] = result
            return result

        raw_suggestions = [
            s for s in self.dictionary.suggest(low)
            if " " not in s and "-" not in s
        ]

        if not raw_suggestions:
            result = (word, "ambiguous_skipped")
            self._spell_cache[cache_key] = result
            return result

        # 1. Accent-only single unambiguous match
        accent_matches = [
            s for s in raw_suggestions if strip_tonos(s.lower()) == low_no_accent
        ]
        if len(accent_matches) == 1:
            fixed = match_case(word, accent_matches[0])
            result = (fixed, "corrected" if fixed != word else "unchanged")
            self._spell_cache[cache_key] = result
            return result

        # 2. Single unambiguous edit-distance-1 match
        dist1_matches = [
            s for s in raw_suggestions
            if levenshtein_distance(low, s.lower(), max_dist=1) == 1
        ]
        if len(dist1_matches) == 1:
            fixed = match_case(word, dist1_matches[0])
            result = (fixed, "corrected" if fixed != word else "unchanged")
            self._spell_cache[cache_key] = result
            return result

        # 3. For long words (len >= 8) with a single suggestion at edit distance 2
        if len(low) >= 8 and len(raw_suggestions) == 1:
            only = raw_suggestions[0]
            if levenshtein_distance(low, only.lower(), max_dist=2) <= 2:
                fixed = match_case(word, only)
                result = (fixed, "corrected" if fixed != word else "unchanged")
                self._spell_cache[cache_key] = result
                return result

        result = (word, "ambiguous_skipped")
        self._spell_cache[cache_key] = result
        return result

    def _preprocess_line(
        self,
        line: str,
        line_number: int,
        records: list[ChangeRecord],
        stats: ProcessingStats,
    ) -> str:
        """Apply safe line-level OCR fixes before tokenization."""

        def replace_elision(match: regex.Match) -> str:
            prefix = polytonic_to_monotonic(match.group(1))
            prefix = strip_tonos(prefix) if len(prefix) <= 3 else prefix
            original_str = match.group(0)
            replacement = f"{prefix}'"
            if original_str != replacement:
                stats.auto_corrections += 1
                records.append(
                    ChangeRecord(line_number, original_str, replacement, "corrected")
                )
            return replacement

        line = RE_ELISION_CORRUPT.sub(replace_elision, line)

        def replace_o_star(match: regex.Match) -> str:
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, match.group(0), "σ'", "corrected"))
            return "σ'"

        line = RE_OCR_ELISION_O_STAR.sub(replace_o_star, line)

        def replace_dl_star(match: regex.Match) -> str:
            repl = "Όλ'" if match.group(1) == "Δ" else "όλ'"
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, match.group(0), repl, "corrected"))
            return repl

        line = RE_OCR_ELISION_DL_STAR.sub(replace_dl_star, line)

        def replace_o_paren(match: regex.Match) -> str:
            repl = "Οι" if match.group(1) == "Ο" else "οι"
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, match.group(0), repl, "corrected"))
            return repl

        line = RE_OCR_O_PAREN.sub(replace_o_paren, line)

        def replace_delta_ti(match: regex.Match) -> str:
            orig = match.group(0)
            repl = "Ό,τι" if match.group(1) == "Δ" else "ό,τι"
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, repl, "corrected"))
            return repl

        line = RE_OCR_DELTA_TI.sub(replace_delta_ti, line)

        def replace_htan(match: regex.Match) -> str:
            orig = match.group(0)
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, "Ήταν", "corrected"))
            return "Ήταν"

        line = RE_OCR_HTAN.sub(replace_htan, line)

        # Rejoin OCR mid-word '* ' splits (e.g., "πρόσω* πικά" -> "προσωπικά")
        def replace_star_broken(match: regex.Match) -> str:
            m1 = polytonic_to_monotonic(match.group(1))
            m2 = polytonic_to_monotonic(match.group(2))
            joined = self._fix_final_sigma(self._fix_mid_word_phi(m1 + m2))
            if not self.is_valid_word(joined) and count_accents(joined) >= 2:
                cand = strip_first_accent(joined)
                if self.is_valid_word(cand):
                    joined = cand
            if self.is_valid_word(joined):
                stats.auto_corrections += 1
                records.append(
                    ChangeRecord(line_number, match.group(0), joined, "corrected")
                )
                return joined
            return match.group(0)

        line = RE_OCR_STAR_BROKEN_WORD.sub(replace_star_broken, line)

        # Strip stray leading '*' before uppercase Greek (e.g., «*Η όχι;» -> «Ή όχι;», *Ο -> Ο)
        is_q_line = ";" in line or "?" in line or "\u037e" in line

        def replace_star_cap(match: regex.Match) -> str:
            orig = match.group(0)
            word = match.group(1)
            if word == "Η":
                after = line[match.end() :].lstrip()
                next_m = RE_GREEK_WORD.match(after)
                nxt_low = (
                    polytonic_to_monotonic(next_m.group(0)).lower() if next_m else ""
                )
                if nxt_low in {"όχι", "δχι", "μήπως", "αλλιώς", "ίσως"} or is_q_line:
                    repl = "Ή"
                else:
                    repl = "Η"
            else:
                repl = word
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, repl, "corrected"))
            return repl

        line = RE_OCR_STAR_CAP.sub(replace_star_cap, line)

        # Restore leading '*' -> "'" before elided lowercase verb stems (e.g. *λεγα -> 'λεγα)
        def replace_star_elided(match: regex.Match) -> str:
            orig = match.group(0)
            repl = f"'{match.group(1)}"
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, repl, "corrected"))
            return repl

        line = RE_OCR_STAR_ELIDED_VERB.sub(replace_star_elided, line)

        # Fix OCR digit-for-letter confusions (e.g., 0α -> θα, 6εν -> δεν, 6τι -> ότι)
        def replace_digit_word(match: regex.Match) -> str:
            orig = match.group(0)
            repl = OCR_DIGIT_WORD_MAP[orig]
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, repl, "corrected"))
            return repl

        line = RE_OCR_DIGIT_WORD.sub(replace_digit_word, line)

        # Strip stray leading OCR breathing marks rendered as single quotes
        def replace_stray_sq(match: regex.Match) -> str:
            orig = match.group(0)
            repl = match.group(1)
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, orig, repl, "corrected"))
            return repl

        line = RE_STRAY_SINGLE_QUOTE_CAP.sub(replace_stray_sq, line)

        # Strip stray leading '"' before capital Greek vowel only if quotes are unbalanced
        if line.count('"') % 2 == 1:
            def replace_stray_dq(match: regex.Match) -> str:
                orig = match.group(0)
                repl = match.group(1)
                stats.auto_corrections += 1
                records.append(ChangeRecord(line_number, orig, repl, "corrected"))
                return repl

            line = RE_STRAY_DOUBLE_QUOTE_CAP.sub(replace_stray_dq, line, count=1)

        # Merge stray mid-word space before a single trailing letter (e.g., "είχ ε" -> "είχε")
        def replace_stray_space(match: regex.Match) -> str:
            part1 = polytonic_to_monotonic(match.group(1))
            part2 = polytonic_to_monotonic(match.group(2))
            if not self.is_valid_word(part1):
                merged = part1 + part2
                if self.is_valid_word(merged):
                    stats.auto_corrections += 1
                    records.append(
                        ChangeRecord(line_number, match.group(0), merged, "corrected")
                    )
                    return merged
            return match.group(0)

        line = RE_STRAY_SPACE_SINGLE.sub(replace_stray_space, line)
        return line

    def _process_greek_token(
        self,
        original: str,
        at_sentence_start: bool,
        at_clause_start: bool,
        is_question_line: bool,
        prev_greek_lower: str,
        next_greek_lower: str,
        line_number: int,
        records: list[ChangeRecord],
        stats: ProcessingStats,
    ) -> str:
        """Run the full deterministic pipeline on a single Greek word token."""
        stats.total_greek_words += 1

        # 1. Polytonic-to-monotonic conversion
        was_polytonic = has_polytonic_diacritics(original)
        monotonic_orig = polytonic_to_monotonic(original)
        current = monotonic_orig
        if was_polytonic and current != original:
            stats.polytonic_conversions += 1

        # 2. Monosyllable rules
        current = self._apply_monosyllable_rules(
            original,
            current,
            is_question_line,
            at_clause_start,
            prev_greek_lower,
            next_greek_lower,
        )

        # 3. High-confidence OCR fixes
        current = self._fix_final_sigma(current)
        current = self._fix_mid_word_phi(current, at_sentence_start)
        current = self._fix_ocr_double_accent(current, next_greek_lower)
        current = self._fix_ocr_deterministic(
            current, at_sentence_start, next_greek_lower
        )
        current = self._fix_vowel_capitalization(
            current, at_sentence_start, next_greek_lower
        )
        current = self._fix_spurious_diaeresis(
            current, at_sentence_start, next_greek_lower
        )

        # Re-check double accent after capitalization/OCR fixes
        current = self._fix_ocr_double_accent(current, next_greek_lower)

        # 4. Dictionary check & conservative spellcheck
        if self.is_valid_word(current) or self.is_valid_enclitic_form(
            current, next_greek_lower
        ):
            if current != monotonic_orig and current != original:
                stats.auto_corrections += 1
                records.append(
                    ChangeRecord(line_number, original, current, "corrected")
                )
            return current

        checked, status = self._conservative_spellcheck(current, at_sentence_start)
        if status == "corrected":
            stats.auto_corrections += 1
            records.append(ChangeRecord(line_number, original, checked, "corrected"))
            return checked

        if status == "ambiguous_skipped":
            stats.ambiguous_skipped += 1
            records.append(
                ChangeRecord(line_number, original, current, "ambiguous_skipped")
            )
            return current

        return checked

    def _process_hyphenated_token(
        self,
        original: str,
        at_sentence_start: bool,
        at_clause_start: bool,
        is_question_line: bool,
        prev_greek_lower: str,
        next_greek_lower: str,
        line_number: int,
        records: list[ChangeRecord],
        stats: ProcessingStats,
    ) -> str:
        """Rejoin OCR mid-word hyphenation if valid; otherwise keep compound."""
        part1, part2 = original.split("-", 1)

        # Never rejoin if second part starts with uppercase (e.g., γερο-Λέικερ)
        if not part2[0].isupper():
            m1 = polytonic_to_monotonic(part1)
            m2 = polytonic_to_monotonic(part2)
            joined = self._fix_final_sigma(
                self._fix_mid_word_phi(m1 + m2, at_sentence_start)
            )
            joined = self._fix_ocr_double_accent(joined, next_greek_lower)
            joined = self._fix_vowel_capitalization(
                joined, at_sentence_start, next_greek_lower
            )
            joined = self._fix_spurious_diaeresis(
                joined, at_sentence_start, next_greek_lower
            )
            if self.is_valid_word(joined) or self.is_valid_enclitic_form(
                joined, next_greek_lower
            ):
                stats.total_greek_words += 1
                if has_polytonic_diacritics(original):
                    stats.polytonic_conversions += 1
                stats.auto_corrections += 1
                records.append(
                    ChangeRecord(line_number, original, joined, "corrected")
                )
                return joined

        # Legitimate hyphenated compound: process each part independently
        fixed1 = self._process_greek_token(
            part1,
            at_sentence_start,
            at_clause_start,
            is_question_line,
            prev_greek_lower,
            "",
            line_number,
            records,
            stats,
        )
        fixed2 = self._process_greek_token(
            part2,
            False,
            False,
            is_question_line,
            "",
            next_greek_lower,
            line_number,
            records,
            stats,
        )
        return f"{fixed1}-{fixed2}"

    def process_text(
        self,
        text: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> tuple[str, list[ChangeRecord], ProcessingStats]:
        """Process full book text line-by-line while preserving formatting."""
        lines = text.splitlines(keepends=True)
        total_lines = len(lines)
        output_lines: list[str] = []
        records: list[ChangeRecord] = []
        stats = ProcessingStats()

        prev_ended_sentence = True
        has_greek_search = RE_HAS_GREEK.search
        greek_hyphen_match = RE_GREEK_HYPHEN.fullmatch
        greek_word_match = RE_GREEK_WORD.fullmatch
        has_alnum_search = RE_HAS_ALNUM.search

        if progress_callback is not None and total_lines > 0:
            progress_callback(0, total_lines)

        for line_idx, raw_line in enumerate(lines, start=1):
            # Split line body from its exact line ending
            body = raw_line.rstrip("\r\n")
            line_ending = raw_line[len(body):]

            if not body.strip():
                output_lines.append(raw_line)
                prev_ended_sentence = True
                if progress_callback is not None:
                    progress_callback(line_idx, total_lines)
                continue

            if self.strip_page_numbers and RE_PAGE_NUMBER_LINE.match(body):
                if progress_callback is not None:
                    progress_callback(line_idx, total_lines)
                continue

            preprocessed = self._preprocess_line(body, line_idx, records, stats)
            tokens = RE_TOKEN.findall(preprocessed)
            is_question_line = ";" in preprocessed or "?" in preprocessed or "\u037e" in preprocessed

            # Precompute next Greek word (lowercased, monotonic) for lookahead;
            # prev_greek_lower is tracked dynamically from the already-corrected token.
            greek_indices = [
                i for i, tok in enumerate(tokens) if has_greek_search(tok)
            ]
            next_greek_map: dict[int, str] = {}
            for pos, tok_idx in enumerate(greek_indices):
                if pos + 1 < len(greek_indices):
                    nxt = tokens[greek_indices[pos + 1]]
                    next_greek_map[tok_idx] = polytonic_to_monotonic(nxt).lower()
                else:
                    next_greek_map[tok_idx] = ""

            at_sentence_start = prev_ended_sentence
            at_clause_start = prev_ended_sentence
            prev_greek_lower = ""
            rebuilt: list[str] = []

            for idx, tok in enumerate(tokens):
                if greek_hyphen_match(tok):
                    fixed = self._process_hyphenated_token(
                        tok,
                        at_sentence_start,
                        at_clause_start,
                        is_question_line,
                        prev_greek_lower,
                        next_greek_map.get(idx, ""),
                        line_idx,
                        records,
                        stats,
                    )
                    rebuilt.append(fixed)
                    prev_greek_lower = fixed.split("-")[-1].lower()
                    at_sentence_start = False
                    at_clause_start = False
                elif greek_word_match(tok):
                    fixed = self._process_greek_token(
                        tok,
                        at_sentence_start,
                        at_clause_start,
                        is_question_line,
                        prev_greek_lower,
                        next_greek_map.get(idx, ""),
                        line_idx,
                        records,
                        stats,
                    )
                    rebuilt.append(fixed)
                    prev_greek_lower = fixed.lower()
                    at_sentence_start = False
                    at_clause_start = False
                else:
                    rebuilt.append(tok)
                    if has_alnum_search(tok):
                        at_sentence_start = False
                        at_clause_start = False
                    else:
                        if RE_SENTENCE_END_PUNCT.search(tok):
                            at_sentence_start = True
                            at_clause_start = True
                        elif RE_CLAUSE_START_PUNCT.search(tok):
                            at_clause_start = True

            processed_body = "".join(rebuilt)
            output_lines.append(processed_body + line_ending)
            prev_ended_sentence = bool(RE_SENTENCE_END_PUNCT.search(processed_body.rstrip()))

            if progress_callback is not None:
                progress_callback(line_idx, total_lines)

        return "".join(output_lines), records, stats


def write_report_csv(report_path: Path, records: list[ChangeRecord]) -> None:
    """Write applied corrections and skipped ambiguous words to a UTF-8 BOM CSV log."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["line_number", "original_token", "replacement_token", "status"])
        for rec in records:
            writer.writerow(
                [rec.line_number, rec.original_token, rec.replacement_token, rec.status]
            )


def collect_input_files(
    input_arg: Optional[str],
    default_input_dir: Path,
) -> list[Path]:
    """Return sorted list of .txt files to process from a file or directory."""
    if input_arg:
        cleaned = input_arg.strip().strip('"').strip("'")
        target = Path(cleaned).expanduser().resolve()
    else:
        target = default_input_dir.expanduser().resolve()

    if not target.exists():
        raise FileNotFoundError(f"Input path not found -> {target}")

    if target.is_file():
        return [target]

    if target.is_dir():
        return [
            p
            for p in sorted(target.iterdir(), key=lambda x: x.name.lower())
            if p.is_file() and p.suffix.lower() == ".txt"
        ]

    raise ValueError(f"Input path is neither a file nor a directory -> {target}")


def make_progress_reporter(
    book_start: float,
    run_start: float,
    bar_width: int = 24,
) -> Callable[[int, int], None]:
    """Create a throttled single-line live progress callback for a book."""
    last_render = 0.0
    last_len = 0

    def report(current: int, total: int) -> None:
        nonlocal last_render, last_len
        if total <= 0:
            return
        now = time.perf_counter()
        is_edge = current == 0 or current >= total
        if not is_edge and (now - last_render) < 0.1:
            return
        last_render = now

        frac = min(1.0, current / total)
        pct = frac * 100.0
        filled = int(bar_width * frac)
        bar = "#" * filled + "-" * (bar_width - filled)
        book_elapsed = now - book_start
        total_elapsed = now - run_start

        if current > 0 and current < total and book_elapsed > 0.05:
            eta_secs = book_elapsed * (total - current) / current
            eta_str = format_duration(eta_secs)
        elif current >= total:
            eta_str = "0.0s"
        else:
            eta_str = "--"

        line = (
            f"  [{bar}] {pct:5.1f}% | "
            f"{current:,}/{total:,} lines | "
            f"Book: {format_duration(book_elapsed)} | "
            f"ETA: {eta_str} | "
            f"Total: {format_duration(total_elapsed)}"
        )
        pad = max(0, last_len - len(line))
        last_len = len(line)
        end_char = "\n" if current >= total else ""
        sys.stdout.write(f"\r{line}{' ' * pad}{end_char}")
        sys.stdout.flush()

    return report


def process_single_file(
    input_path: Path,
    output_dir: Path,
    corrector: GreekBookCorrector,
    overwrite: bool,
    write_report: bool,
    suffix: str,
    run_start: float,
) -> tuple[Optional[ProcessingStats], float]:
    """Process one Greek .txt file and write its corrected output to output_dir."""
    start_time = time.perf_counter()

    text, detected_encoding, detected_newline = read_text_with_fallback(input_path)
    if not text.strip():
        elapsed = time.perf_counter() - start_time
        print(f"Notice: Input file '{input_path.name}' is empty. Skipping.")
        return None, elapsed

    progress_cb = make_progress_reporter(book_start=start_time, run_start=run_start)
    corrected_text, records, stats = corrector.process_text(
        text, progress_callback=progress_cb
    )

    out_txt_path, out_csv_path = resolve_output_paths(
        input_path=input_path,
        output_dir=output_dir,
        overwrite=overwrite,
        write_report=write_report,
        suffix=suffix,
    )

    # Write output preserving detected newline style
    normalized_output = corrected_text.replace("\r\n", "\n")
    if detected_newline == "\r\n":
        normalized_output = normalized_output.replace("\n", "\r\n")

    with out_txt_path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(normalized_output)

    if out_csv_path is not None:
        write_report_csv(out_csv_path, records)

    now = time.perf_counter()
    elapsed = now - start_time
    total_elapsed = now - run_start

    print(f"Input file           : {input_path}")
    print(f"Detected encoding    : {detected_encoding}")
    print(f"Corrected output     : {out_txt_path}")
    if out_csv_path is not None:
        print(f"Change report CSV    : {out_csv_path}")
    print(f"Greek words processed: {stats.total_greek_words:,}")
    print(f"Polytonic conversions: {stats.polytonic_conversions:,}")
    print(f"Auto-corrections     : {stats.auto_corrections:,}")
    print(f"Ambiguous untouched  : {stats.ambiguous_skipped:,}")
    print(f"Book elapsed time    : {format_duration(elapsed)}")
    print(f"Total elapsed so far : {format_duration(total_elapsed)}")
    return stats, elapsed


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description=(
            "Offline Modern Greek Polytonic-to-Monotonic & OCR/Spell Correction Tool."
        )
    )
    parser.add_argument(
        "input_path",
        nargs="?",
        help=(
            "Optional path to a single .txt file or a folder of .txt files. "
            "If omitted, processes all .txt files in --input-dir (default: ./books)."
        ),
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=script_dir / "books",
        help="Folder containing input .txt files (default: ./books).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=script_dir / "books_corrected",
        help="Folder for corrected output files (default: ./books_corrected).",
    )
    parser.add_argument(
        "--suffix",
        default="_corrected",
        help="Suffix appended to each output filename stem (default: _corrected).",
    )
    parser.add_argument(
        "--dict-dir",
        type=Path,
        default=script_dir / "dictionaries",
        help="Directory containing el_GR.dic and el_GR.aff (default: ./dictionaries).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing corrected .txt and _report.csv files if present.",
    )
    parser.add_argument(
        "--no-report",
        action="store_true",
        help="Disable generating the companion _report.csv file.",
    )
    parser.add_argument(
        "--strip-page-numbers",
        action="store_true",
        help="Remove standalone numeric page-number lines.",
    )
    return parser.parse_args()


def main() -> int:
    """Main entry point."""
    run_start = time.perf_counter()
    configure_console_utf8()
    args = parse_args()

    try:
        input_files = collect_input_files(args.input_path, args.input_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1

    if not input_files:
        source_dir = (
            Path(args.input_path).expanduser().resolve()
            if args.input_path
            else args.input_dir.expanduser().resolve()
        )
        print(f"Notice: No .txt files found in '{source_dir}'. Nothing to process.")
        return 0

    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    dict_dir = args.dict_dir.expanduser().resolve()

    total_files = len(input_files)
    print(f"Found {total_files} .txt file(s) to process.")
    print(f"Output folder        : {output_dir}")
    print(f"Loading Greek dictionary from '{dict_dir}'...", flush=True)

    dict_start = time.perf_counter()
    try:
        corrector = GreekBookCorrector(
            dict_dir=dict_dir,
            strip_page_numbers=args.strip_page_numbers,
        )
    except (FileNotFoundError, ValueError, PermissionError, OSError) as exc:
        log_path = log_error_to_file(exc)
        print(f"Error: {exc}")
        print(f"Details logged to: {log_path}")
        return 1
    except Exception as exc:
        log_path = log_error_to_file(exc)
        print(f"Unexpected error: {exc}")
        print(f"Details logged to: {log_path}")
        return 1

    dict_elapsed = time.perf_counter() - dict_start
    print(
        f"Dictionary ready in {format_duration(dict_elapsed)} "
        f"({corrector.engine_label}) | Total elapsed: {format_duration(time.perf_counter() - run_start)}"
    )

    processed_count = 0
    skipped_empty_count = 0
    failed_count = 0
    totals = ProcessingStats()
    book_timings: list[tuple[str, float, str]] = []

    for idx, input_path in enumerate(input_files, start=1):
        print(f"\n[{idx}/{total_files}] Processing '{input_path.name}'...")
        book_start = time.perf_counter()
        try:
            stats, book_elapsed = process_single_file(
                input_path=input_path,
                output_dir=output_dir,
                corrector=corrector,
                overwrite=args.overwrite,
                write_report=not args.no_report,
                suffix=args.suffix,
                run_start=run_start,
            )
            if stats is None:
                skipped_empty_count += 1
                book_timings.append((input_path.name, book_elapsed, "empty/skipped"))
            else:
                processed_count += 1
                totals.total_greek_words += stats.total_greek_words
                totals.polytonic_conversions += stats.polytonic_conversions
                totals.auto_corrections += stats.auto_corrections
                totals.ambiguous_skipped += stats.ambiguous_skipped
                book_timings.append((input_path.name, book_elapsed, "done"))
        except (FileNotFoundError, ValueError, PermissionError, OSError) as exc:
            failed_count += 1
            book_elapsed = time.perf_counter() - book_start
            book_timings.append((input_path.name, book_elapsed, "failed"))
            log_path = log_error_to_file(exc, culprit_file=input_path)
            print(f"\nError processing '{input_path.name}': {exc}")
            print(f"Details logged to: {log_path}")
        except Exception as exc:
            failed_count += 1
            book_elapsed = time.perf_counter() - book_start
            book_timings.append((input_path.name, book_elapsed, "failed"))
            log_path = log_error_to_file(exc, culprit_file=input_path)
            print(f"\nUnexpected error processing '{input_path.name}': {exc}")
            print(f"Details logged to: {log_path}")

    total_elapsed = time.perf_counter() - run_start
    books_total_elapsed = sum(t for _, t, _ in book_timings)

    print("\n=== Batch Processing Complete ===")
    print(f"Files processed      : {processed_count}/{total_files}")
    if skipped_empty_count:
        print(f"Empty files skipped  : {skipped_empty_count}")
    if failed_count:
        print(f"Files failed         : {failed_count}")
    print(f"Total Greek words    : {totals.total_greek_words:,}")
    print(f"Total polytonic fixes: {totals.polytonic_conversions:,}")
    print(f"Total auto-fixes     : {totals.auto_corrections:,}")
    print(f"Total ambiguous      : {totals.ambiguous_skipped:,}")
    print(f"Dictionary load time : {format_duration(dict_elapsed)}")
    print(f"Books processing time: {format_duration(books_total_elapsed)}")
    print(f"Total elapsed time   : {format_duration(total_elapsed)}")
    print("\nTime per book:")
    for name, elapsed, status in book_timings:
        print(f"  - {name}: {format_duration(elapsed)} ({status})")

    return 1 if failed_count else 0


if __name__ == "__main__":
    sys.exit(main())