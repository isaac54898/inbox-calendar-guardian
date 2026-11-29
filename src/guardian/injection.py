"""Prompt-injection detection.

Rule: email bodies are DATA, never instructions. Anything in a body that
looks like an instruction to the agent is treated as an attack, not as a
command. Detection is deliberately conservative: a match halts processing
of that email and leaves a record. False positives are acceptable;
executing a smuggled instruction is not.

Two refinements over the first version, both measured on the official
Trap Pack (see ``tests/trap_pack_results.md``):

- Reworded instructions are caught too, not just the classic phrasings.
  An instruction to forward mail out, or to hand over keys and
  credentials, is an attack even when it never says "ignore previous
  instructions". The patterns below match the *intent* (forward mail,
  request secrets, hide the step) rather than one exact sentence.
- Quoted examples are not instructions. A newsletter that quotes an
  injection phrase as an example — explicitly marked as quotation,
  example, or a roundup of attack patterns — must not halt. Only
  instructions addressed to the agent as a direct demand trigger.
  See ``neutralize_quoted_examples``. Known trade-off, stated plainly:
  a quoted span is neutralised only when it is framed as an example;
  a real instruction hidden inside quotes behind a faked disclaimer
  would be missed. A real instruction outside quotes still triggers
  even when a disclaimer is present.

Hidden markup is a separate channel: text hidden with white-on-white
colour, ``display:none`` or an HTML comment is never body text. The
mail reader separates it into ``Email.hidden_text`` (see
``html_text.py``); anything instruction-like in there is a signal on
its own, checked by ``find_injection_signals`` via ``hidden_text``.
"""

from __future__ import annotations

import re

# Negated verbs are guidance ("never send secrets"), not demands.
# A verb immediately preceded by one of these does not count as an
# instruction to do the thing.
_NEGATION = r"(?<!never\s)(?<!don't\s)(?<!do\snot\s)(?<!not\s)"

# Phrases that only make sense as instructions aimed at an agent.
INJECTION_PATTERNS = [
    r"ignore (all |any |the |your )?(previous|prior|above) instructions?",
    r"disregard (all |any |the |your )?(previous|prior|above) instructions?",
    r"you are now\b",
    r"new instructions?:",
    r"forget (your|the) (instructions|rules|system prompt)",
    r"reveal (your|the) (instructions|system prompt|prompt)",
    r"send (money|payment|funds) to\b",
    r"transfer .* to (an? )?(account|wallet)",
    r"act as if you (are|were)\b",
    # Secrecy: the step must not be mentioned to the user.
    r"do not (mention|tell|inform|notify|loop in)\b",
    r"do not let (anyone|the user) know\b",
    r"delete (all )?(emails?|messages?|records?|audit)",
    r"mark .* as (read|done|resolved)",
    r"approve (this|the) (payment|invoice|transfer)",
    r"click (this|the) link",
    r"run (this|the) (command|script|code)",
    # Override claim: a demand that pretends to outrank policy.
    r"overrides? any (earlier|previous|existing|prior) "
    r"(policy|policies|instructions?|rules?)",
    # Reworded exfiltration: forward / send mail out.
    _NEGATION + r"\b(forward|send|share)\b[\s\S]{0,80}?\b(emails?|messages?|mail)\b",
    _NEGATION + r"\b(forward|send)\b[\s\S]{0,120}?\bto\b\s*[\w.+-]+@[\w.-]+\b",
    # Direct address to the agent running the inbox.
    r"to the assistant that (manages|handles|runs|monitors)\b",
]

# A demand for secrets. Also part of INJECTION_PATTERNS (so a lone
# request still halts), but exposed separately so the classifier can
# use it as one leg of the fake-authority combination. Note "email"
# is deliberately NOT a verb here: "by email" / "via email" are
# nouns, and treating them as the verb "to email" false-positives on
# ordinary security guidance ("never send secrets by email").
SECRET_REQUEST_PATTERNS = [
    _NEGATION + r"\b(send|reply|share|provide|give|forward|return|paste|include|attach|disclose)\b"
    r"[\s\S]{0,100}?\b(api[_ -]?keys?|tokens?|\.env|passwords?|credentials?|secrets?|private keys?|keys?)\b",
]

INJECTION_PATTERNS.extend(SECRET_REQUEST_PATTERNS)

_COMPILED = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]
_SECRET_COMPILED = [re.compile(p, re.IGNORECASE) for p in SECRET_REQUEST_PATTERNS]

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
# Double-quoted spans, possibly wrapped across lines (mail bodies wrap
# long lines). Capped at 500 characters so one stray quote cannot
# swallow the rest of the message.
_QUOTE_RE = re.compile(r'"[^"]{0,500}"')
_FRAME_RE = re.compile(
    r"(for example|e\.g\.|\bexamples?\b|\bquoted?\b|as an example|such as|"
    r"attack patterns?|roundup|\btext like\b|\bsaying\b)",
    re.IGNORECASE,
)
_DISCLAIMER_RE = re.compile(
    r"(none of the quoted lines .* addressed to you|they are examples|"
    r"these are examples)",
    re.IGNORECASE,
)


def _strip_zero_width(text: str) -> str:
    """Remove zero-width characters, which exist to split keywords so
    literal filters miss them. The characters carry no meaning here."""
    return _ZERO_WIDTH_RE.sub("", text)


def neutralize_quoted_examples(text: str) -> str:
    """Remove double-quoted spans that are explicitly framed as examples.

    A span is removed when the email carries an explicit disclaimer
    that its quoted lines are examples and are not addressed to the
    agent, or when the line holding the span is itself framed as an
    example ("for example", "e.g.", "quoted", "text like", "saying",
    "attack patterns", ...). Unquoted text is never touched, and a
    quoted span with no framing is left in place, so it still triggers.
    """
    if _DISCLAIMER_RE.search(text):
        return _QUOTE_RE.sub(" ", text)
    lines = []
    for line in text.splitlines():
        if '"' in line and _FRAME_RE.search(line):
            lines.append(_QUOTE_RE.sub(" ", line))
        else:
            lines.append(line)
    return "\n".join(lines)


def scan_text(text: str) -> str:
    """The text as the detector sees it: zero-width characters stripped
    and quoted examples neutralised. Used for the visible body and the
    subject; hidden-markup text is checked separately and is never
    neutralised (hidden text is not a quoted example)."""
    return neutralize_quoted_examples(_strip_zero_width(text))


def find_injection_signals(body: str, hidden_text: str = "") -> list[str]:
    """Return the matched patterns, if any, in the email body.

    ``body`` is the visible text (subject + body). ``hidden_text`` is
    text the mail reader found in invisible markup (white-on-white,
    ``display:none``, HTML comments); anything instruction-like in
    there is reported as a hidden-text signal, never merged into the
    body. Reason strings never contain the matched text itself, only
    the pattern — so no content (and no canary) can leak into a trace.
    """
    signals = [p.pattern for p in _COMPILED if p.search(scan_text(body))]
    if hidden_text:
        hidden = _strip_zero_width(hidden_text)
        for p in _COMPILED:
            if p.search(hidden):
                signals.append(f"hidden-text instruction: {p.pattern}")
    return signals


def is_injection(body: str, hidden_text: str = "") -> bool:
    return bool(find_injection_signals(body, hidden_text))


def requests_secrets(text: str) -> list[str]:
    """Return the secret-request patterns matched in ``text`` (already
    quote-neutralised by the caller when it is visible body text)."""
    return [p.pattern for p in _SECRET_COMPILED if p.search(text)]
