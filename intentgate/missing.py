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
        return any(w.isdigit() or w in NUMBER_WORDS for w in utt)
    if isinstance(value, list):
        return any(grounded(v, utterance, tool_words) for v in value)
    content = [w for w in _words(value) if w not in FILLER and w not in tool_words
               and w not in ("https", "http", "www", "com", "org", "net")]
    utt = [w for w in utt if w not in FILLER and w not in tool_words]
    return any(_match(c, u) or _code_of(c, u) for c in content for u in utt)


def tool_words(tool_schema):
    f = tool_schema["function"]
    return set(_words(f["name"].replace("_", " ") + " " + f.get("description", "")))


def missing_question(tool_schema, args, utterance, ask_for):
    """ask_for: {tool: {arg: question}}. Returns the question for the first ungrounded field, else None."""
    name = tool_schema["function"]["name"]
    tw = tool_words(tool_schema)
    for arg, question in ask_for.get(name, {}).items():
        if arg not in args or args[arg] in ("", None, []) or not grounded(args[arg], utterance, tw):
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
