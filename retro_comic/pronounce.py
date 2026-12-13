"""Pronunciation fixes: respell a word so Polly says it right.

Two plain-text files, one rule per line, printed spelling = spoken spelling:

  assets/series/<series>/pronunciation.txt   for every issue of the series
  comics/<issue>/pronunciation.txt           for one issue (wins over the series file)

  # comment
  बॉंड = बॉन्ड
  छू-मंतर = छू मंतर

Only the text sent to Polly changes. The script, the review page and the bubbles keep the
printed spelling. A rule matches whole words only, and longer rules are applied first.
Changing a rule re-synthesizes only the lines that contain it (the audio cache is keyed
on the spoken text).
"""
import re

# Devanagari vowel signs are not \w, so add the block, minus the danda and double danda (। ॥)
_LETTER = r"\w\u0900-\u0963\u0966-\u097F"


def _read(path):
    rules = {}
    if not path.exists():
        return rules
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" not in line:
            raise SystemExit(f"{path}:{n}: expected 'printed = spoken', got {line!r}")
        printed, spoken = (x.strip() for x in line.split("=", 1))
        if printed:
            rules[printed] = spoken
    return rules


def rules_for(comic):
    rules = {}
    if comic.series:
        rules.update(_read(comic.series.dir / "pronunciation.txt"))
    rules.update(_read(comic.dir / "pronunciation.txt"))
    return rules


def _pattern(rules):
    words = sorted(rules, key=len, reverse=True)
    return re.compile(f"(?<![{_LETTER}])(" + "|".join(map(re.escape, words)) + f")(?![{_LETTER}])")


def respell(comic, text):
    if not hasattr(comic, "_pron"):
        rules = rules_for(comic)
        comic._pron = (rules, _pattern(rules) if rules else None)
    rules, pat = comic._pron
    return pat.sub(lambda m: rules[m.group(1)], text) if pat else text
