"""Mask personal data before any text is sent to an LLM. Uses rules only, no LLM."""

import re

_SEP = r"[-\s]?"
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
CNIC = re.compile(rf"(?<![\d-])\d{{5}}{_SEP}\d{{7}}{_SEP}\d(?![\d-])")
PHONE = re.compile(rf"(?<![\d+])(?:(?:\+|00)92{_SEP}|0)3\d{{2}}{_SEP}\d{{7}}(?!\d)")
MR_NUMBER = re.compile(
    r"\b(?:MRN|MR|M\.R\.|medical record|hospital(?=[ \t]*(?:number|no|#)))[ \t]*(?:(?:number|no|num)\b\.?|#)?[ \t]*[:#.]?[ \t]*"
    r"(?P<value>(?=[A-Z/-]*\d[\dA-Z/-]{2})[A-Z\d][A-Z\d/-]*)",
    re.IGNORECASE,
)
BIRTH_DATE = re.compile(
    r"\b(?:d\.?o\.?b\.?|date of birth|birth date|born(?: on)?)[ \t]*[:\-]?[ \t]*"
    r"(?P<value>\d{1,4}[-/. ]\d{1,2}[-/. ]\d{1,4}|\d{1,2}[ -][A-Za-z]{3,9}[ ,-]+\d{4}"
    r"|[A-Za-z]{3,9} \d{1,2},? \d{4})",
    re.IGNORECASE,
)

# A name word is an initial ("A.") or a word; "Khan." must not continue into the next sentence.
_ANY_WORD = r"(?:[A-Za-z]\.|[A-Za-z][A-Za-z'’-]*)"
_CAP_WORD = r"(?:[A-Z]\.|[A-Z][A-Za-z'’-]*)"
_START = r"(?:^|[|,;\t]|[ ]{2})[ \t]*"

# "Name:" style labels are trusted, so the value may be lower case or on the next line.
NAME_LABEL = re.compile(
    rf"{_START}(?:patient(?:'s)?[ \t]+name|name(?:[ \t]+of[ \t]+patient)?|"
    rf"(?:father|husband|mother|guardian|attendant)(?:'s)?(?:[ \t]+name)?)[ \t]*[:\-][ \t]*\n?[ \t]*"
    rf"(?P<value>{_ANY_WORD}(?:[ \t]{_ANY_WORD}){{0,5}})",
    re.IGNORECASE | re.MULTILINE,
)
# "Patient:" is often followed by a description, so require capitalised words.
PATIENT_LABEL = re.compile(
    rf"{_START}(?:Patient|PATIENT)[ \t]*:[ \t]*(?P<value>{_CAP_WORD}(?:[ \t]{_CAP_WORD}){{1,4}})",
    re.MULTILINE,
)
RELATION = re.compile(rf"\b[SDWsdw]/[Oo]\b[:.]?[ \t]*(?P<value>{_CAP_WORD}(?:[ \t]{_CAP_WORD}){{0,3}})")
TITLE = re.compile(
    # Upper-case "MR" without a dot is usually magnetic resonance, not a title.
    rf"\b(?:Mr|Mrs|Ms|Miss|Mst|MR(?=\.)|MRS|MS(?=\.)|MISS)\b\.?[ \t]*"
    rf"(?P<value>{_CAP_WORD}(?:[ \t]{_CAP_WORD}){{0,3}})"
)
DOCTOR = re.compile(
    rf"\b(?:Dr|DR|Prof|PROF)\b\.?[ \t]*(?P<value>{_CAP_WORD}(?:[ \t]{_CAP_WORD}){{0,3}})"
)
URDU_NAME = re.compile(
    r"(?:مریض کا نام|نام)[ \t]*[:：۔-][ \t]*(?P<value>[؀-ۿ]+(?:[ \t][؀-ۿ]+){0,4})"
)

# Words that end a name, because the next field often follows on the same line.
STOP_WORDS = set(
    """age aged sex gender male female dob date mr mrn cnic nic id no number phone mobile contact
    address ward bed room admission admitted discharge discharged diagnosis procedure history chief
    complaint hospital department consultant doctor physician surgeon is was has had presented
    underwent the this a an he she who with and for of in on at to from status name patient unknown
    not none nil n/a na year years old summary report father husband mother cell email panel
    blood performed advised reviewed seen will""".split()
)


def _clean_name(value: str) -> str:
    words = []
    for word in value.split():
        if word.lower().strip(".'’-") in STOP_WORDS and not re.fullmatch(r"[A-Z]\.", word):
            break
        words.append(word)
    # A single initial on its own is not a useful name.
    return " ".join(words) if any(len(w.strip(".")) > 1 for w in words) else ""


class Masker:
    """Masks the documents of one claim so the same person keeps the same placeholder.

    `mapping` (placeholder -> original) must stay local and never be sent to an LLM.
    """

    def __init__(self) -> None:
        self.mapping: dict[str, str] = {}
        self._placeholders: dict[tuple[str, str], str] = {}
        self._names: dict[str, str] = {}  # name -> placeholder

    def _placeholder(self, kind: str, value: str) -> str:
        key = (kind, re.sub(r"\W", "", value).casefold())
        if key not in self._placeholders:
            count = sum(1 for used, _ in self._placeholders if used == kind) + 1
            self._placeholders[key] = f"[{kind}_{count}]"
            self.mapping[self._placeholders[key]] = value
        return self._placeholders[key]

    def _learn_name(self, kind: str, raw: str) -> None:
        name = _clean_name(raw)
        if not name or name.casefold() in (known.casefold() for known in self._names):
            return
        words = {w.strip(".").casefold() for w in name.split()}
        for known, placeholder in self._names.items():
            known_words = {w.strip(".").casefold() for w in known.split()}
            if placeholder.startswith(f"[{kind}_") and words <= known_words:
                self._names[name] = placeholder  # "Mr. Khan" after "Ahmed Khan"
                return
        placeholder = self._placeholder(kind, name)
        self._names[name] = placeholder
        if kind == "PATIENT":  # also hide later mentions by first or last name only
            for word in name.split():
                if len(word.strip(".")) >= 3 and word.lower() not in STOP_WORDS:
                    self._names.setdefault(word, placeholder)

    def learn(self, text: str) -> None:
        """Collect names from one document."""
        for match in NAME_LABEL.finditer(text):
            value = match["value"]
            if re.match(r"[ \t]*:", text[match.end():]):
                # The last word belongs to the next label ("Ahmed Khan Age: 45").
                if "\n" in match[0].strip():
                    continue  # the whole next line is another label
                value = value.rpartition(" ")[0]
            self._learn_name("PATIENT", value)
        for pattern in (PATIENT_LABEL, URDU_NAME, RELATION, TITLE):
            for match in pattern.finditer(text):
                self._learn_name("PATIENT", match["value"])
        for match in DOCTOR.finditer(text):
            self._learn_name("DOCTOR", match["value"])

    def _mask_value(self, pattern: re.Pattern, kind: str, text: str) -> str:
        """Replace only the `value` group, keeping the label readable."""
        def replace(match: re.Match) -> str:
            start, end = match.start("value") - match.start(), match.end("value") - match.start()
            whole = match[0]
            return whole[:start] + self._placeholder(kind, match["value"]) + whole[end:]

        return pattern.sub(replace, text)

    def mask(self, text: str) -> str:
        """Return masked text. Line breaks are never changed, so line numbers still match."""
        self.learn(text)
        for pattern, kind in ((EMAIL, "EMAIL"), (CNIC, "ID"), (PHONE, "PHONE")):
            text = pattern.sub(lambda m, kind=kind: self._placeholder(kind, m[0]), text)
        text = self._mask_value(BIRTH_DATE, "DOB", text)
        text = self._mask_value(MR_NUMBER, "ID", text)
        for name in sorted(self._names, key=len, reverse=True):
            placeholder = self._names[name]
            # Lower-case single words could be ordinary text, so match those as capitalised only.
            variants = {name} if " " in name else {name.capitalize(), name.upper()}
            flags = re.IGNORECASE if " " in name else 0
            options = "|".join(re.escape(v) for v in variants)
            text = re.sub(rf"(?<![\w\[])(?:{options})(?![\w\]])", placeholder, text, flags=flags)
        return text

    def mask_all(self, texts: list[str]) -> list[str]:
        """Mask several documents, using names found in any of them."""
        for text in texts:
            self.learn(text)
        return [self.mask(text) for text in texts]

    def unmask(self, text: str) -> str:
        """Put the original values back, for local display only."""
        return re.sub(r"\[[A-Z]+_\d+\]", lambda m: self.mapping.get(m[0], m[0]), text)


def scrub_identifiers(text: str) -> str:
    """Last-line guard used by llm.py: remove ID numbers, phones and emails from any prompt."""
    for pattern, label in ((EMAIL, "[EMAIL]"), (CNIC, "[ID]"), (PHONE, "[PHONE]")):
        text = pattern.sub(label, text)
    return text
