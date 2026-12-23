"""Decode files the way people really save them, and tidy the text inside."""

from __future__ import annotations

import codecs
import re
import unicodedata

UTF16_MARKS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
WORKBOOK_MARKS = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0")  # .xlsx and .xls
# In a name, these show that a Mac file was read with the Windows alphabet.
MAC_TRACES = re.compile("[‚„…†‡Ÿ]")
# Letters that Unicode does not split into a plain letter plus an accent.
PLAIN_LETTERS = str.maketrans(
    {"ı": "i", "ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L"}
)


def clean(value: object) -> str:
    return unicodedata.normalize("NFC", " ".join(str(value).split()))


def to_ascii(value: str) -> str:
    """Çevre -> Cevre. Characters without a plain equivalent are dropped."""
    decomposed = unicodedata.normalize("NFKD", value.translate(PLAIN_LETTERS))
    return decomposed.encode("ascii", "ignore").decode("ascii")


def decode_text(data: bytes, label: str) -> tuple[str, str]:
    """Return the text and the encoding it was saved in.

    Excel on Turkish Windows saves a plain "CSV" as Windows-1254, not UTF-8. Reading
    that as UTF-8 destroys letters, so every file goes through here, and anything
    other than UTF-8 is reported so that someone can look at the names.
    """
    if data.startswith(WORKBOOK_MARKS):
        if label.lower().endswith(".zip"):
            raise ValueError(f"{label} is a ZIP archive. Unpack it and choose the file inside.")
        raise ValueError(
            f"{label} is an Excel workbook. In Excel, save it as 'CSV UTF-8' and choose that file."
        )
    if data.startswith(UTF16_MARKS):
        candidates = [("UTF-16", "utf-16")]
    else:
        candidates = [
            ("UTF-8", "utf-8-sig"),
            ("Windows-1254", "cp1254"),
            ("Mac Turkish", "mac_turkish"),
        ]
    for name, codec in candidates:
        try:
            text = data.decode(codec)
        except UnicodeDecodeError:
            continue
        if "\0" in text or (codec == "cp1254" and MAC_TRACES.search(text)):
            continue
        return text, name
    raise ValueError(f"Cannot read the letters in {label}. Save it as 'CSV UTF-8' and try again.")


def misread(value: str) -> str | None:
    """Return the intended text when UTF-8 was once opened as Windows text (DoÄŸan)."""
    if value.isascii():
        return None
    for codec in ("cp1254", "cp1252"):
        try:
            return value.encode(codec).decode("utf-8")
        except UnicodeError:
            continue
    return None
