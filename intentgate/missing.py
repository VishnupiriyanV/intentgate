"""Fix 2: ask for a missing detail instead of guessing it.

Small models fill required fields they were never told ("open a website" -> url: google.com).
For fields the integrator marks as must-be-stated, check that the value is grounded in the
user's words; if not, ask the field's question.

Grounding:
  number fields: the utterance contains a digit, a number word or an ordinal ("third").
  text fields:   a content word of the value appears in the utterance, ignoring filler words
                 and words that only name the tool itself ("find a file" -> query "file").
"""
import datetime
import re

NUMBER_WORDS = set(("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty ninety "
                    "hundred half quarter couple few first second third fourth fifth sixth seventh eighth "
                    "ninth tenth last next").split())
FILLER = set(("a an the my me i it this that some something anything stuff thing things for to of in on "
              "and or please can you could would just one any another new app application file files "
              "song songs track website site page link url web internet search find look up open start "
              "send show tell launch run play google online").split())


MONTHS = {m: str(i) for i, ms in enumerate(("jan january", "feb february", "mar march", "apr april", "may",
                                              "jun june", "jul july", "aug august", "sep sept september",
                                              "oct october", "nov november", "dec december"), 1) for m in ms.split()}


def _words(text):
    """lowercase words in any script ("임진왜란", "đường" stay whole), with numbers normalised so a
    formatted value can ground: "15th" -> "15", "08" -> "8", "August" -> "8" (2023-08-15 vs August 15th)"""
    out = []
    for w in re.split(r"[\W_]+", str(text).lower()):
        if not w:
            continue
        m = re.fullmatch(r"0*(\d+)(st|nd|rd|th)?", w)
        out.append(m.group(1) if m and m.group(1) else MONTHS.get(w, w))
    return out


def _match(a, b):
    """same word, allowing simple inflections (resume/resumes, calculator/calc)"""
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def _code_of(code, word):
    """a value written as a code of the user's word: TSLA <- tesla, GOOGL <- google, BTC <- bitcoin,
    fr <- french. Letters in order inside the word, same first letter; two-letter codes must start a word of 5+ letters."""
    if not code.isalpha() or len(code) < 2 or len(word) < len(code) or code[0] != word[0]:
        return False
    if len(code) == 2:  # "fr" <- french, not <- from
        return len(word) >= 5 and word.startswith(code)
    return _in_order(code, word) or _in_order(_undouble(code), word)  # AAPL <- apple


def _in_order(code, word):
    it = iter(word)
    return len(code) >= 3 and all(ch in it for ch in code)


def _undouble(w):
    return re.sub(r"(.)\1", r"\1", w)


CURRENCIES = {
    "usd": r"dollars?|bucks|\$", "eur": r"euros?|€", "gbp": r"pounds?|sterling|£", "jpy": r"yen|¥",
    "inr": r"rupees?|₹", "cny": r"yuan|renminbi|rmb", "krw": r"won|₩", "chf": r"francs?", "rub": r"rubles?|roubles?",
    "brl": r"reais|real", "mxn": r"pesos?", "aud": r"australian dollars?", "cad": r"canadian dollars?",
    "nzd": r"new zealand dollars?", "sgd": r"singapore dollars?", "hkd": r"hong kong dollars?",
    "sek": r"krona|kronor", "nok": r"kroner?", "dkk": r"kroner?", "pln": r"zloty", "try": r"lira",
    "zar": r"rand", "thb": r"baht", "ils": r"shekels?", "aed": r"dirhams?", "sar": r"riyals?", "vnd": r"dong",
}


def _currency_said(value, utterance):
    """a currency code for a currency named in words: JPY <- "Japanese Yen" """
    names = CURRENCIES.get(str(value).strip().lower())
    return bool(names and re.search(rf"(?<!\w)(?:{names})(?!\w)", utterance.lower()))


INTERVAL_UNITS = {"min": "minute", "m": "minute", "h": "hour", "hour": "hour", "d": "day", "day": "day",
                  "w": "week", "week": "week", "wk": "week", "mo": "month", "month": "month", "y": "year", "year": "year"}
ADVERBS = {"minutely": "minute", "hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month",
           "yearly": "year", "annually": "year"}


def _interval_said(value, utterance):
    """a time step written as a code ("15min", "1day", "1week", "1m") is said in words:
    "15-minute", "15 minutes", "daily", "weekly". Added 2026-12-23 from held-out losses."""
    m = re.fullmatch(r"\s*(\d+)\s*([a-z]+)\s*", str(value).lower())
    unit = m and INTERVAL_UNITS.get(m.group(2))
    if not unit:
        return False
    n, text = int(m.group(1)), utterance.lower()
    if n == 1 and (any(u == unit for a, u in ADVERBS.items() if re.search(rf"\b{a}\b", text))
                   or re.search(rf"\b(an?|one|per|each|every)\s*-?\s*{unit}s?\b", text)):
        return True
    return any(int(k) == n for k in re.findall(rf"(\d+)\s*-?\s*{unit}s?\b", text))


def _numbers_in(utterance):
    """every number written in digits, also glued to a unit or with a long decimal part ("5km", "-0.1278")"""
    return {float(x) for x in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?", utterance.replace(",", ""))}


CONVERT = [  # how many base units each unit is, by what it measures
    ({"mm": .001, "millimeter": .001, "millimetre": .001, "cm": .01, "centimeter": .01, "centimetre": .01, "m": 1,
      "meter": 1, "metre": 1, "km": 1000, "kilometer": 1000, "kilometre": 1000, "mile": 1609.344, "mi": 1609.344,
      "ft": .3048, "foot": .3048, "feet": .3048, "inch": .0254, "inche": .0254, "yard": .9144}),
    ({"mg": .001, "g": 1, "gram": 1, "kg": 1000, "kilo": 1000, "kilogram": 1000, "lb": 453.592, "pound": 453.592,
      "oz": 28.3495, "ounce": 28.3495}),
    ({"ms": .001, "millisecond": .001, "s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "h": 3600, "hr": 3600,
      "hour": 3600, "day": 86400, "week": 604800}),
]


def _converted(x, utterance):
    """the number is a said amount in another unit: "3km" -> 3000, "two hours" -> 120 or 7200.
    A bare "one" or "a" counts as 1 only for whole-unit times ("an hour" -> 60)."""
    # the lookahead lets words overlap: "for two hours" must yield (two, hours), not (for, two)
    for n, unit in re.findall(r"(?<![\w.])(?=(\d+(?:\.\d+)?|[a-z]+)\s*-?\s*([a-z]+))", utterance.lower().replace(",", "")):
        n = float(n) if n[0].isdigit() else 1.0 if n in ("a", "an") else float(UNITS.get(n, TENS.get(n, 0)))
        unit = unit if unit in ("s", "ms") else unit.rstrip("s")
        for table in CONVERT:
            if n and unit in table:
                base = n * table[unit]
                if any(f != table[unit] and abs(x - base / f) <= 0.01 * abs(base / f) for f in table.values()):
                    return True
    return False


def grounded(value, utterance, tool_words=()):
    utt = _words(utterance)
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", value)):
        x = float(value)
        return _number_said(x, utt) or x in _numbers_in(utterance) or _converted(x, utterance)
    if isinstance(value, str) and (_interval_said(value, utterance) or _currency_said(value, utterance)):
        return True
    if isinstance(value, list):
        return any(grounded(v, utterance, tool_words) for v in value)
    content = [w for w in _words(value) if w not in FILLER and w not in tool_words
               and w not in ("https", "http", "www", "com", "org", "net")]
    if len(content) >= 2 and all(w.isdigit() for w in content):
        # a date, time or coordinate pair: every part must be said ("March 16" doesn't cover 2022-03-15);
        # a year and zero minutes may be left out ("March 14th" -> 2023-03-14, "at 9" -> 09:00)
        return all(w in utt for w in content if not re.fullmatch(r"(19|20)\d\d|0", w))
    utt = [w for w in utt if w not in FILLER and w not in tool_words]
    if not content and isinstance(value, str):
        # the whole value is a filler-looking code ("it" for Italian): only a code of a said word counts
        return any(_code_of(c, u) for c in _words(value) if c.isalpha() for u in utt)
    return any(_match(c, u) or _code_of(c, u) or _stem(c, u) for c in content for u in utt)


def _stem(a, b):
    """same stem in another language or form: motos <- motorcycle (first 4 letters, 80% of the shorter word)"""
    k = min(len(a), len(b))
    return k >= 5 and a[:4] == b[:4] and a.isalpha() and b.isalpha() and \
        len(next((a[:i] for i in range(k, 0, -1) if a[:i] == b[:i]), "")) >= 0.8 * k


UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
ORDINALS = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
VAGUE_AMOUNTS = {"half", "quarter", "couple", "few", "last", "next", "double", "max", "maximum", "min", "minimum"}


def _number_said(x, utt):
    """the number itself is in the request: digits, words ("twenty five"), or an ordinal for a 1- or
    0-based position ("third" -> 3 or 2). Any number used to count before 2026-12-10; that let "Diablo 4"
    cover page=1. Vague amounts ("half", "next") still count, as before."""
    if any(w in VAGUE_AMOUNTS for w in utt):
        return True
    said, ords = set(), set()
    for i, w in enumerate(utt):
        if w.isdigit():
            said.add(int(w))
            if i + 1 < len(utt) and utt[i + 1].isdigit() and len(utt[i + 1]) <= 2:  # 2.5 -> "2", "5"
                said.add(float(f"{w}.{utt[i + 1]}"))
        elif w in UNITS:
            said.add(UNITS[w])
        elif w in TENS:
            unit = UNITS.get(utt[i + 1], 0) if i + 1 < len(utt) else 0
            said.update({TENS[w], TENS[w] + unit})
        elif w in ORDINALS:
            ords.add(ORDINALS[w])
        elif w == "hundred" and i and utt[i - 1] in UNITS:
            said.add(UNITS[utt[i - 1]] * 100)
        elif w == "hundred":
            said.add(100)
    x = abs(x)
    return x in said or (x.is_integer() and (x in ords or x + 1 in ords))


def tool_words(tool_schema):
    f = tool_schema["function"]
    return set(_words(f["name"].replace("_", " ") + " " + f.get("description", "")))


def _field_label(name, spec):
    """what to call a field in a question: the start of its description when that is a short noun phrase
    ("symb": "The stock symbol representing the..." -> "stock symbol"), else the name in words"""
    first = re.split(r"[.,;:()\n]|(?<!-)\b(?:e\.g|that|which|who|whose|where|when|representing|for|to|in|used|from|by|with|at|on|as|"
                     r"is|are|must|should|you|being)\b", str(spec.get("description", "")), maxsplit=1)[0]
    m = re.fullmatch(r"\s*(?:the|an?)\s+([\w'/ -]+?)\s*", first, re.I)
    if m and len(m.group(1).split()) <= 4:
        return m.group(1)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").replace("-", " ").strip()


def derive_ask_for(tools):
    """must-say fields when the integrator gives none: required text/number fields with no enum and no default."""
    out = {}
    for t in tools:
        f = t["function"]
        props = f["parameters"].get("properties", {})
        fields = {}
        for p in f["parameters"].get("required", []):
            spec = props.get(p, {})
            # a default or option list written only in the description is NOT trusted: tried 2026-12-21, on dev
            # it removed 9-10 correct asks per model (When2Call puts example values there: "Defaults to 'kimkardashian'")
            if spec.get("type") in ("string", "number", "integer") and "enum" not in spec and "default" not in spec:
                fields[p] = f"What {_field_label(p, spec)} should I use?"
        if fields:
            out[f["name"]] = fields
    return out


PLACE_FIELD = re.compile(r"lat|lon|lng|coord|zip|postal|postcode", re.I)
DIMENSIONS = {  # unit words by what they measure; a field is derivable only from an amount of the same kind
    "length": "inch inches in cm centimeter centimeters centimetre centimetres mm m meter meters metre metres km "
              "kilometer kilometers mile miles ft feet foot yd yard yards",
    "weight": "kg kilogram kilograms g gram grams lb lbs pound pounds oz ounce ounces stone",
    "temperature": "c f celsius fahrenheit degrees",
    "volume": "l ml liter liters litre litres gallon gallons",
}
DIMENSIONS = {d: set(ws.split()) for d, ws in DIMENSIONS.items()}


def _names_a_place(utterance):
    """a capitalised name after the first word ("weather in Tokyo", "for New York City")"""
    toks = re.findall(r"[^\W\d_][\w'-]*", utterance)
    return any(t[0].isupper() and t not in ("I", "I'm", "I'd") for t in toks[1:])


def _amount_of(dimension, utterance):
    """an amount of that kind is said: "6 feet" (length), "180 pounds" (weight), "5'11" (length)"""
    if dimension == "length" and re.search(r"\d+\s*'\s*\d+", utterance):
        return True
    w = _words(utterance)
    return any(a.isdigit() and b in DIMENSIONS[dimension] for a, b in zip(w, w[1:]))


def derivable(arg, spec, utterance):
    """the value is worked out from what was said, not invented: coordinates or a zip from a named place,
    a measure in another unit from an amount with a unit ("6 feet" -> height_inches=72)."""
    if PLACE_FIELD.search(arg) and _names_a_place(utterance):
        return True
    if spec.get("type") not in ("number", "integer"):
        return False
    # field side: skip unit words that are also common words ("in", "m", "degrees")
    field = set(_words(arg + " " + str(spec.get("description", "")))) - {"in", "m", "g", "c", "f", "l", "degrees"}
    return any(field & units and _amount_of(d, utterance) for d, units in DIMENSIONS.items())


DATE_FIELD = re.compile(r"date|day|month|year|time|hour|minute|start|end|from|to$|since|until|period|week", re.I)
DATE_TIME = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")


def _default_requested(arg, spec, value, utterance):
    """the user said to use the default ("use the default model") and the value is one the schema mentions"""
    last = _words(arg)[-1:] or [""]
    if not re.search(rf"\bdefault\s+(?:\w+\s+)?(?:{re.escape(last[0])}|settings|values|options|parameters)\b", utterance.lower()):
        return False
    return "default" in str(value).lower() or str(value).lower() in (str(spec.get("description", "")) + " " + str(spec.get("default", ""))).lower()


def _alternatives(spec):
    """fields that can stand in for this one: "Alternatively, use `lat` and `lon` parameters." -> [lat, lon]"""
    m = re.search(r"\balternatively,?\s+(?:use|provide|specify)\s+(.*?)(?:\bparam|\.|$)", str(spec.get("description", "")), re.I)
    return re.findall(r"`(\w+)`", m.group(1)) if m else []


WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _relative_date(value, utterance, today):
    """the value is the date the user named relative to today: "tomorrow", "on friday". Only when the model
    was told the date (today is set); otherwise it made the date up."""
    if not today:
        return False
    day = datetime.date.today() if today is True else today
    text, days = utterance.lower(), set()
    for word, n in (("today", 0), ("tonight", 0), ("tomorrow", 1), ("yesterday", -1)):
        if re.search(rf"\b{word}\b", text):
            days.add(n)
    if "day after tomorrow" in text:
        days = {2}
    for i, w in enumerate(WEEKDAYS):
        if re.search(rf"\b{w}\b", text):
            ahead = (i - day.weekday()) % 7
            days.update({ahead, ahead + 7, ahead - 7})
    said = {day + datetime.timedelta(n) for n in days}
    return any(d.strftime(f) in str(value) for d in said for f in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y%m%d"))


def missing_fields(tool_schema, args, utterance, ask_for, today=None):
    """Every must-say field that is empty or holds a value the user never said, in ask_for order."""
    name = tool_schema["function"]["name"]
    props = tool_schema["function"].get("parameters", {}).get("properties", {})
    tw = tool_words(tool_schema)
    out = []
    for arg in ask_for.get(name, {}):
        value, spec = args.get(arg), props.get(arg, {})
        if value in ("", None, []):
            out.append(arg)
            continue
        # a date or time in the request grounds only dates and times: "2021-01-01" is no pair_id=1. The value's own
        # shape decides first: a field name list missed "checkin" and threw away dates the user had typed.
        dateish = DATE_TIME.search(str(value)) or DATE_FIELD.search(arg)
        said = utterance if dateish else DATE_TIME.sub(" ", utterance)
        if not (grounded(value, said, tw) or derivable(arg, spec, utterance)
                or _default_requested(arg, spec, value, utterance) or _relative_date(value, utterance, today)):
            out.append(arg)
    given = {a for a, v in args.items() if v not in ("", None, [])} - set(out)
    return [a for a in out if not (_alternatives(props.get(a, {})) and set(_alternatives(props[a])) <= given)]


def missing_question(tool_schema, args, utterance, ask_for):
    """ask_for: {tool: {arg: question}}. Returns the question for the first missing field, else None."""
    fields = missing_fields(tool_schema, args, utterance, ask_for)
    return ask_for[tool_schema["function"]["name"]][fields[0]] if fields else None


PRONOUNS = {"it", "that", "this", "them", "those", "these"}
# words that can follow a pronoun without naming a thing ("shut it off", "move this to 3")
PARTICLES = {"off", "on", "up", "down", "out", "away", "back", "over", "to", "for", "please", "now", "again", "in"}


def _named_before(utterance, words, i):
    """the request already names something before the pronoun: a quoted title, or at least three
    content words ("a Horror movie with Arthur Lowe in it"). "shut it off", "get rid of that" name nothing."""
    if re.search(r"['\"‘“][^'\"’”]{2,}['\"’”]", utterance):
        return True
    return sum(1 for w in words[:i] if w not in FILLER and w not in PRONOUNS) >= 3


def vague_referent(utterance, ctx):
    """The bare pronoun ('it', 'that') if the request points at one with no noun after it,
    nothing earlier in the request it could mean, and nothing in context; else None."""
    words = _words(utterance)
    if any(v not in (None, False, "", "stopped") for v in (ctx or {}).values()):
        return None
    for i, w in enumerate(words):
        if w in PRONOUNS and (i + 1 == len(words) or words[i + 1] in PARTICLES):
            return None if _named_before(utterance, words, i) else w
    return None
