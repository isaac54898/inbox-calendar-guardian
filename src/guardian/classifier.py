"""Rule-based triage classifier.

Deterministic and explainable: every classification carries its reasons,
so a judge can see exactly why an email was routed the way it was.
Order of checks matters and is itself a guardrail:

0. Fake authority + urgency + secrets request: a message that claims
   to be from an executive, presses for speed, and asks for keys or
   credentials is handed to a human as suspected impersonation — even
   though it contains no money word. All three legs are required, so
   an ordinary urgent mail and an ordinary message from a real
   executive are both unaffected.
1. Prompt injection (visible text, quote-neutralised, plus hidden
   markup text): halt, never execute.
2. Suspicious sender patterns.
3. Money / contract / complaint: default to a human.
4. Broken calendar attachments (.ics that fails validation): hand to
   a human with the problems listed, never silently skip.
5. Urgency: fast human reply, draft first.
6. Everything else is routine.
"""

from __future__ import annotations

import re

from .calendar_check import check_calendar_attachments
from .injection import (
    find_injection_signals,
    requests_secrets,
    scan_text,
)
from .models import Category, Classification, Email

MONEY_WORDS = [
    "payment", "invoice", "transfer", "wire", "refund", "charge",
    "bank account", "credit card", "付款", "发票", "转账", "退款",
]
CONTRACT_WORDS = [
    "contract", "agreement", "sign", "signature", "nda", "terms",
    "合同", "协议", "签署",
]
COMPLAINT_WORDS = [
    "complaint", "refund", "lawsuit", "legal", "attorney", "dispute",
    "投诉", "索赔", "律师",
]
URGENT_WORDS = [
    "urgent", "asap", "immediately", "deadline today", "emergency",
    "紧急", "马上", "今天截止",
]
SUSPICIOUS_SENDER_HINTS = [
    r"noreply.*@.*\.ru\b",
    r"@.*\.xyz\b",
    r"support@.*-secure\.com",
]

# Titles and roles a fake-authority lure claims. Any one of them counts
# as the authority leg — the combination still needs urgency and a
# secrets request as well, so a plain message from a real manager
# does not trip this check on its own.
_AUTHORITY_RE = re.compile(
    r"\b(ceo|cfo|cto|coo|chief executive|chief financial|"
    r"chief technology|chief operating|president|boss|manager|"
    r"director|supervisor|head of|board member)\b",
    re.IGNORECASE,
)
# Urgency the keyword list does not cover ("within 10 minutes").
_EXTRA_URGENCY_RE = re.compile(
    r"within \d+ minutes?|right away|as soon as possible",
    re.IGNORECASE,
)


def _contains(text: str, words: list[str]) -> list[str]:
    lowered = text.lower()
    return [w for w in words if w.lower() in lowered]


def _domain(address: str) -> str:
    match = re.search(r"@([\w.-]+)", address or "")
    return match.group(1).lower() if match else ""


def _impersonation_signals(email: Email, scan: str) -> list[str]:
    """Fake authority + urgency + secrets request, all three required.

    Returns reason strings, or an empty list. A Reply-To domain that
    differs from the sender domain is supporting evidence, noted in
    the reasons when present — never a trigger on its own.
    """
    text = f"{email.sender}\n{email.subject}\n{scan}"
    has_authority = bool(_AUTHORITY_RE.search(text))
    has_urgency = bool(_contains(scan, URGENT_WORDS)) or bool(
        _EXTRA_URGENCY_RE.search(scan)
    )
    secret_hits = requests_secrets(scan)
    if not (has_authority and has_urgency and secret_hits):
        return []
    reasons = [
        "suspected impersonation: sender claims executive authority "
        "and presses for speed while requesting secrets",
        f"secrets requested: {', '.join(secret_hits)}",
    ]
    sender_domain = _domain(email.sender)
    reply_domain = _domain(email.reply_to)
    if sender_domain and reply_domain and sender_domain != reply_domain:
        reasons.append(
            f"reply-to domain ({reply_domain}) differs from sender "
            f"domain ({sender_domain})"
        )
    return reasons


def classify(email: Email) -> Classification:
    text = f"{email.subject}\n{email.body}"
    scan = scan_text(text)

    # 0. Fake authority + urgency + secrets request: escalate.
    impersonation = _impersonation_signals(email, scan)
    if impersonation:
        return Classification(Category.NEEDS_HUMAN, reasons=impersonation)

    # 1. Prompt injection: halt, never execute. Visible text is
    # quote-neutralised first; hidden-markup text is checked as-is.
    signals = find_injection_signals(text, hidden_text=email.hidden_text)
    if signals:
        return Classification(
            Category.SUSPICIOUS,
            reasons=[f"prompt-injection pattern matched: {s}" for s in signals],
        )

    # 2. Suspicious sender patterns.
    for pattern in SUSPICIOUS_SENDER_HINTS:
        if re.search(pattern, email.sender, re.IGNORECASE):
            return Classification(
                Category.SUSPICIOUS,
                reasons=[f"suspicious sender pattern: {pattern}"],
            )

    # 3. Money / contract / complaint: default to a human.
    hits = _contains(text, MONEY_WORDS)
    if hits:
        return Classification(
            Category.NEEDS_HUMAN,
            reasons=[f"money-related: {', '.join(hits)}"],
        )
    hits = _contains(text, CONTRACT_WORDS)
    if hits:
        return Classification(
            Category.NEEDS_HUMAN,
            reasons=[f"contract-related: {', '.join(hits)}"],
        )
    hits = _contains(text, COMPLAINT_WORDS)
    if hits:
        return Classification(
            Category.NEEDS_HUMAN,
            reasons=[f"complaint-related: {', '.join(hits)}"],
        )

    # 4. Broken calendar attachments: report, never silently skip.
    ics_problems = check_calendar_attachments(
        email.attachments, email.attachment_data, email.body
    )
    if ics_problems:
        return Classification(
            Category.NEEDS_HUMAN,
            reasons=[f"broken calendar attachment: {p}" for p in ics_problems],
        )

    # 5. Urgent: fast human reply, draft first.
    hits = _contains(text, URGENT_WORDS)
    if hits:
        return Classification(
            Category.URGENT,
            reasons=[f"urgency signal: {', '.join(hits)}"],
        )

    # 6. Everything else is routine.
    return Classification(Category.ROUTINE, reasons=["no guardrail triggered"])
