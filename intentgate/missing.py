"""Fix 2: ask for a missing detail instead of guessing it.

Small models fill required fields they were never told ("open a website" -> url: google.com).
For fields the integrator marks as must-be-stated, check that the value is grounded in the
user's words; if not, ask the field's question.

Grounding:
  number fields: the utterance contains a digit, a number word or an ordinal ("third").
  text fields:   a content word of the value appears in the utterance, ignoring filler words
                 and words that only name the tool itself ("find a file" -> query "file").
"""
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
    it = iter(word)
    return all(ch in it for ch in code)


def grounded(value, utterance, tool_words=()):
    utt = _words(utterance)
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", value)):
        return _number_said(float(value), utt)
    if isinstance(value, list):
        return any(grounded(v, utterance, tool_words) for v in value)
    content = [w for w in _words(value) if w not in FILLER and w not in tool_words
               and w not in ("https", "http", "www", "com", "org", "net")]
    if len(content) >= 2 and all(w.isdigit() for w in content):
        # a date, time or coordinate pair: every part must be said ("March 16" doesn't cover 2022-03-15);
        # a year and zero minutes may be left out ("March 14th" -> 2023-03-14, "at 9" -> 09:00)
        return all(w in utt for w in content if not re.fullmatch(r"(19|20)\d\d|0", w))
    utt = [w for w in utt if w not in FILLER and w not in tool_words]
    return any(_match(c, u) or _code_of(c, u) for c in content for u in utt)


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


# a description that states a default or lists the allowed values: the model can fill or map it, don't ask
HAS_DEFAULT = re.compile(r"\bdefaults?\b", re.I)
HAS_OPTIONS = re.compile(r"\b(valid|possible|allowed|available|accepted|supported|specifiable)\s+(values|options)\b"
                         r"|\boptions are\b|\bone of\b", re.I)


def derive_ask_for(tools):
    """must-say fields when the integrator gives none: required text/number fields with no enum, no
    default and no listed options, in the schema or its description (added 2026-12-21)."""
    out = {}
    for t in tools:
        f = t["function"]
        props = f["parameters"].get("properties", {})
        fields = {}
        for p in f["parameters"].get("required", []):
            spec = props.get(p, {})
            desc = str(spec.get("description", ""))
            if (spec.get("type") in ("string", "number", "integer") and "enum" not in spec and "default" not in spec
                    and not HAS_DEFAULT.search(desc) and not HAS_OPTIONS.search(desc)):
                fields[p] = f"What {p.replace('_', ' ')} should I use?"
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


def missing_question(tool_schema, args, utterance, ask_for):
    """ask_for: {tool: {arg: question}}. Returns the question for the first ungrounded field, else None."""
    name = tool_schema["function"]["name"]
    props = tool_schema["function"].get("parameters", {}).get("properties", {})
    tw = tool_words(tool_schema)
    for arg, question in ask_for.get(name, {}).items():
        if arg not in args or args[arg] in ("", None, []):
            return question
        if not grounded(args[arg], utterance, tw) and not derivable(arg, props.get(arg, {}), utterance):
            return question
    return None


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
