"""The decision-boundary cue: one line at an open question, nowhere else.

Silent on status checks, reply codes, go-aheads and machine-written text; it speaks only when the human asks
for the model's judgement. `classify(prompt)` returns (cue, kind) with kind opinion, decision or depth, or
("", "") for silence.
"""
from __future__ import annotations

import re

CHECK_LINE = ("[decision boundary: open question] Before you recommend: name the criteria you're assuming, "
              "the strongest case for the option you're not recommending, and any frame that would change "
              "the move; say what you checked vs inferred.")
VOICING_TEXT = (" Voice every objection (none costs scope). End with an 'Other angles:' section, 3 lines at "
                "most, that is yours; omit it when there is nothing.")
OPINION_LINE = ("[opinion asked: the human wants your thinking] Your thoughts, every objection (none costs "
                "scope), any tangent or reframe; if a choice is on the table, also the criteria you're "
                "assuming and the strongest case for the option you're not recommending; say what you "
                "checked vs inferred. End with an 'Other angles:' section (3 lines at most) that is yours; omit "
                "it when there is nothing.")
DEPTH_LINE = "[depth dial: the human typed ultrathink]"

ULTRATHINK = re.compile(r"(?<![\w/.-])ultrathink(?![\w/-]|\.\w)", re.I)

# Fire wherever they appear: a judgement is being asked for. The bias is to over-fire, since a false fire
# costs one line and an Off-lens slot that may be empty, while a miss costs an unvoiced objection.
OPINION_CUES = (
    r"\bwhat do (?:you|we) think", r"\bdo you (?:really )?think", r"\byou think (?:we|i) should",
    r"\bwhat (?:would|do) you (?:recommend|suggest|do)\b", r"\b(?:would|do) you recommend",
    r"\bwhat(?:'?s| is| are) your (?:\S+ )?(?:take|opinion|thoughts|view|rec|recommendation)s?\b",
    r"\b(?:get|hear) your (?:honest )?(?:take|opinion|thoughts|view)", r"\bthoughts\s*\?", r"\bwdyt\b",
    r"\bwhat do you make of\b", r"\bhow would you (?:approach|handle|do|tackle)\b",
    r"\b(?:do|would) you agree", r"\bwhy (?:do|would|did) you (?:recommend|suggest|think)",
    r"\bwhy (?:are )?you recommending", r"\bwonder(?:ing)? if (?:we|i) should",
    r"\bdoes (?:that|this) make sense", r"\bwhat (?:you|u) (?:think|reckon)\b",
    r"\b(?:do )?you reckon\b", r"\bany (?:further |other |more )?(?:thoughts|opinions?)\b",
    r"(?m)^\W*(?:further )?thoughts\b", r"\byour (?:\w+ )?(?:thoughts|take|opinions?|views?)\b",
    r"\b(?:want|like|need|love|get|hear|give me) your (?:\w+ )?(?:read|input|gut|instincts?|assessment|thinking)\b",
    r"\bwhat(?:['’]?s| is) your (?:read|gut|instinct|input|assessment|thinking)\b",
    r"\bhow do you (?:feel|see)\b", r"\bare you (?:really |absolutely |100% )?(?:sure|certain)\b",
    r"\b(?:you|u) sure\b[^.!?\n]{0,40}\?", r"\bhow (?:sure|certain) are you\b",
    r"\bhow are you feeling (?:about|on|with)\b",
    r"\bwhy does (?:option \(?[a-e]\b|your (?:rec|recommendation) (?:says?|lists?|puts?))\b",
)

# Fire only inside a sentence that asks (holds a "?"): these phrases also open statements.
DECISION_CUES = (
    r"\bshould we\b", r"\bis it (?:better|worth)\b", r"\bwould it be (?:better|worth)\b",
    r"\bwhich (?:one|option|approach|way|path) (?:should|would|is better|do you)\b", r"\bwhich is better\b",
    r"\bwhich \w+ should (?:we|i)\b", r"\bwhat if we\b", r"\bhow should we\b",
    r"\bwhat should (?:we|i) (?:do|prioriti[sz]e|pick|choose)\b", r"\bwe should prioriti[sz]e\b",
    r"\bwhat(?:'?s| is) the best (?:way|approach|option|move)\b", r"\bpros and cons\b", r"\btrade-?offs?\b",
    r"\bor should\b", r"\bmaybe (?:we|i) (?:need|should)\b", r"\bwhat would (?:we|you|i) do\b",
    r"\bany concerns\b",
    r"\bis there (?:any|a) (?:good |real |particular |other |additional )?reason (?:to|not to)\b",
    r"(?<!\bhow )\bshould i\b(?!\s+(?:[/~]|\.{1,2}/|\.\w))(?!\s+(?:(?:already|also)\s+)?(?:know|be\s+aware)\b)",
    r"\b(?:questions?|things?|anything|something|what) (?:else )?(?:i|we) should\b(?!\s+(?:(?:already|also)\s+)?(?:know|be\s+aware)\b)",
    r"\bshould you (?:open|start|launch|spin|build|run|seat|file|use|add|do|go|wait|kill|stop|keep|drop|cut)\b",
    r"\bhow do you want to\b", r"\bhow can we (?:action|handle|approach|tackle)\b",
)

# A prompt that opens like this was written by a machine (a brief, a wrapper), not typed by the human.
MACHINE_OPENERS = re.compile(
    r"^\s*(?:<[A-Za-z/!]|\[SYSTEM|You are (?!(?:so |very |absolutely |totally |dead |100% )?(?:right|correct)\b|spot on\b)"
    r"|#{1,3} |={3,}|Base directory for this skill)", re.I)
MACHINE_MARKERS = re.compile(r"(?m)^\s*═══")

_OPINION = [re.compile(p, re.I) for p in OPINION_CUES]
_DECISION = [re.compile(p, re.I) for p in DECISION_CUES]
_MACHINE_OPEN: list = []        # a plugin's additions to MACHINE_OPENERS (matched at the start) and MACHINE_MARKERS (anywhere)
_MACHINE_MARK: list = []
_STYLE = {"label": "Other angles", "who": "the human"}


def extend(opinion_cues=(), decision_cues=(), machine_openers=(), machine_markers=(), label=None, who=None) -> None:
    """What a plugin adds: cue patterns core does not have yet, the openers and markers that mean a machine wrote the prompt, the
    name of the closing section (`label`, default "Other angles") and of the person (`who`, default "the human"). A pattern core
    already holds is skipped. Everything compiles before anything is stored, so a bad pattern fails the plugin's load and leaves
    core's lists as they were. `plugins.reset()` takes every addition back (`reset_extensions`)."""
    adds = []
    for pats, lst, flags in ((opinion_cues, _OPINION, re.I), (decision_cues, _DECISION, re.I),
                             (machine_openers, _MACHINE_OPEN, re.I), (machine_markers, _MACHINE_MARK, re.M)):
        have = {r.pattern for r in lst}
        for p in pats:
            if p not in have:
                have.add(p)
                adds.append((lst, re.compile(p, flags)))
    for lst, rx in adds:
        lst.append(rx)
    if label:
        _STYLE["label"] = str(label)
    if who:
        _STYLE["who"] = str(who)


def reset_extensions() -> None:
    del _OPINION[len(OPINION_CUES):], _DECISION[len(DECISION_CUES):]
    _MACHINE_OPEN.clear()
    _MACHINE_MARK.clear()
    _STYLE.update(label="Other angles", who="the human")


_GRATITUDE = re.compile(
    r"\b(?:(?:thanks|thank you|thx|ty)(?: so much| a lot| again| for all)?(?: for)?|appreciated|loved|liked|enjoyed)"
    r"\s+your (?:\w+ )?(?:thoughts|take|opinions?|views?|read|input|gut|instincts?|assessment|thinking)\b", re.I)
_PASTE = re.compile(r"<pasted_content\b[^>]*>.*?(?:</pasted_content\b[^>]*>|\Z)", re.S | re.I)
_URL = re.compile(r"\S+://\S+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n")


def is_machine(own: str) -> bool:
    return bool(MACHINE_OPENERS.match(own) or MACHINE_MARKERS.search(own)
                or any(r.match(own) for r in _MACHINE_OPEN) or any(r.search(own) for r in _MACHINE_MARK))


def classify(prompt: str) -> tuple:
    """(cue, kind) for this prompt; ("", "") = stay silent. Pasted material is dropped first."""
    if not isinstance(prompt, str) or not prompt.strip():
        return "", ""
    own = _PASTE.sub(" ", prompt)
    if is_machine(own):
        return "", ""
    own = _GRATITUDE.sub(" ", own)
    for rx in _OPINION:
        m = rx.search(own)
        if m:
            return m.group(0).lower(), "opinion"
    for sentence in _SENTENCE_BREAK.split(own):
        q = _URL.sub(" ", sentence)
        if "?" not in q:
            continue
        for rx in _DECISION:
            m = rx.search(q)
            if m:
                return m.group(0).lower(), "decision"
    m = ULTRATHINK.search(_URL.sub(" ", own))
    return (m.group(0).lower(), "depth") if m else ("", "")


def render(kind: str) -> str:
    text = (OPINION_LINE if kind == "opinion" else DEPTH_LINE + VOICING_TEXT if kind == "depth" else CHECK_LINE + VOICING_TEXT)
    names = {"Other angles": _STYLE["label"], "the human": _STYLE["who"]}
    return re.sub("Other angles|the human", lambda m: names[m.group(0)], text)           # one pass: a name is never re-read
