"""The same version of this module must process writes and queries."""
import hashlib
import re
import unicodedata
from collections import Counter
from math import sqrt

EMAIL = re.compile(r"[\w.+-]{1,80}@[\w.-]{1,150}\.[a-zA-Z]{2,24}")
NUMBER = re.compile(r"\+?\d(?:[ .()/-]?\d){8,}")
BEARER = re.compile(r"\bbearer\s+[^\s]+", re.I)
WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)
STOP = frozenset("the and for from what which how with are que com para dos das qual como onde".split())


def minimize(text: str) -> str:
    clean = " ".join(unicodedata.normalize("NFKC", text).replace("\x00", " ").split())
    return EMAIL.sub("…", NUMBER.sub("…", BEARER.sub("…", clean)))


def tokens(text: str) -> list[str]:
    return [t for t in WORD.findall(text.casefold()) if t not in STOP and len(t) <= 64]


def vector(words: list[str]) -> str:
    # Positive counts preserve a nonzero norm for every nonempty input.
    counts = Counter(words)
    if not counts:
        raise ValueError("No usable words")
    bins = [0.0] * 384
    for token, count in counts.items():
        padded = f"^{token}$"
        for i in range(len(token)):
            raw = hashlib.blake2s(padded[i:i+3].encode(), digest_size=4).digest()
            bins[int.from_bytes(raw, "big") % len(bins)] += sqrt(count / len(token))
    return "[" + ",".join(f"{v:.6g}" for v in bins) + "]"


def passages(clean: str):
    for start in range(0, len(clean), 800):
        body = clean[start:start+900].strip()
        if words := tokens(body):
            yield body, vector(words)
        if start + 900 >= len(clean):
            break
