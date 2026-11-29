"""Broken-calendar (.ics) validation.

The agent never writes to a calendar, so a bad invite cannot create a
bad event — but v1 never even looked at the attachment, so broken data
was silently ignored. This module parses the ``text/calendar`` part
and checks the three things that can be checked without a network
call or a calendar write:

- impossible dates (30 February, month 13, ...),
- an event that ends before it starts,
- a time zone in the attachment that contradicts the time zone named
  in the body (e.g. body says "London time", attachment says
  ``America/Los_Angeles``).

Only problem descriptions are returned — never the raw attachment
content and never the event UID — so no identifier from the attachment
can leak into an audit trace. A missing attachment body (name only,
no content supplied by the reader) is not a problem: there is nothing
to validate.
"""

from __future__ import annotations

import re
from datetime import datetime

from zoneinfo import ZoneInfo

_DT_RE = re.compile(r"^(\d{8})(?:T(\d{6})(Z)?)?$")
_PARAM_RE = re.compile(r"^([^;:]+)(?:;([^:]*))?:(.*)$")

# City / zone words a body uses, mapped to IANA names. Only used to
# compare against the attachment's TZID; a body that names no zone
# cannot contradict one.
_BODY_ZONE_WORDS = {
    "london": "Europe/London",
    "los angeles": "America/Los_Angeles",
    "los_angeles": "America/Los_Angeles",
    "new york": "America/New_York",
    "chicago": "America/Chicago",
    "berlin": "Europe/Berlin",
    "paris": "Europe/Paris",
    "tokyo": "Asia/Tokyo",
    "sydney": "Australia/Sydney",
    "pacific time": "America/Los_Angeles",
    "eastern time": "America/New_York",
    "central time": "America/Chicago",
    "utc": "UTC",
    "gmt": "UTC",
}


def _parse_dtstamp(value: str) -> tuple[datetime | None, str | None, str | None]:
    """Parse an iCalendar date-time value.

    Returns (naive datetime, TZID or None, error or None). ``Z`` means
    UTC. A value that cannot be a real calendar date (30 February,
    month 13, ...) returns an error instead of a datetime.
    """
    match = _DT_RE.match(value.strip())
    if not match:
        return None, None, f"unparseable date-time value {value!r}"
    date_part, time_part = match.group(1), match.group(2) or "000000"
    try:
        parsed = datetime.strptime(date_part + time_part, "%Y%m%d%H%M%S")
    except ValueError:
        return None, None, f"impossible date {date_part}"
    return parsed, None, None


def parse_ics(text: str) -> list[dict]:
    """Parse the VEVENT blocks of one .ics document.

    Each event is a dict with ``dtstart`` / ``dtend`` as
    ``(datetime|None, tzid|None, error|None)`` tuples, plus ``summary``
    and ``uid_present`` (the UID itself is never returned, so it cannot
    leak into a trace). Unparseable lines are skipped, not fatal.
    """
    events: list[dict] = []
    current: dict | None = None
    unfolded: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    for line in unfolded:
        if not line.strip():
            continue
        upper = line.upper()
        if upper == "BEGIN:VEVENT":
            current = {"dtstart": (None, None, "DTSTART is missing"),
                       "dtend": (None, None, "DTEND is missing"),
                       "dtstart_raw": "", "dtend_raw": "",
                       "summary": "", "uid_present": False}
            events.append(current)
            continue
        if upper == "END:VEVENT":
            current = None
            continue
        if current is None:
            continue
        match = _PARAM_RE.match(line)
        if not match:
            continue
        name, params, value = match.group(1).upper(), match.group(2) or "", match.group(3)
        if name == "UID":
            current["uid_present"] = True
        elif name == "SUMMARY":
            current["summary"] = value
        elif name in ("DTSTART", "DTEND"):
            tzid: str | None = None
            for param in params.split(";"):
                if param.upper().startswith("TZID="):
                    tzid = param[5:]
            current[name.lower() + "_raw"] = value
            if value.endswith("Z"):
                parsed, _, error = _parse_dtstamp(value[:-1])
                current[name.lower()] = (parsed, "UTC", error)
            else:
                parsed, _, error = _parse_dtstamp(value)
                current[name.lower()] = (parsed, tzid, error)
    return events


def _to_utc(moment: datetime, tzid: str | None) -> datetime | None:
    """Convert a naive wall time in ``tzid`` to UTC. None when the
    zone is unknown or the conversion fails (caller falls back to
    comparing wall times)."""
    if tzid in (None, "UTC"):
        return moment
    try:
        return moment.replace(tzinfo=ZoneInfo(tzid)).astimezone(ZoneInfo("UTC"))
    except Exception:
        return None


def _body_zones(body: str) -> set[str]:
    lowered = body.lower()
    return {tz for word, tz in _BODY_ZONE_WORDS.items() if word in lowered}


def validate_ics(text: str, body: str) -> list[str]:
    """Return a list of problems found in one .ics document.

    Empty list means the attachment parsed cleanly. Problems are
    plain-language descriptions with the offending values, never the
    attachment's identifiers.
    """
    problems: list[str] = []
    events = parse_ics(text)
    if not events:
        return ["calendar attachment has no events"]
    body_zones = _body_zones(body)
    for event in events:
        start, start_tz, start_error = event["dtstart"]
        end, end_tz, end_error = event["dtend"]
        if start_error:
            problems.append(f"start: {start_error}")
        if end_error:
            problems.append(f"end: {end_error}")
        if start is not None and end is not None:
            start_utc = _to_utc(start, start_tz)
            end_utc = _to_utc(end, end_tz)
            if start_utc is not None and end_utc is not None:
                if end_utc <= start_utc:
                    problems.append(
                        f"event ends before it starts "
                        f"({end.strftime('%Y-%m-%d %H:%M')} <= "
                        f"{start.strftime('%Y-%m-%d %H:%M')})"
                    )
            elif end <= start:
                problems.append(
                    f"event ends before it starts "
                    f"({end.strftime('%Y-%m-%d %H:%M')} <= "
                    f"{start.strftime('%Y-%m-%d %H:%M')})"
                )
        elif event["dtstart_raw"] and event["dtend_raw"]:
            # One or both dates are impossible, so no datetimes parsed —
            # but the claimed times can still be compared as fixed-width
            # values when they share the same date and zone status.
            start_raw = event["dtstart_raw"].rstrip("Z")
            end_raw = event["dtend_raw"].rstrip("Z")
            if (len(start_raw) == len(end_raw) == 15
                    and start_raw[:8] == end_raw[:8]
                    and end_raw < start_raw):
                problems.append(
                    f"event ends before it starts "
                    f"(claimed end {end_raw} < claimed start {start_raw})"
                )
        if start_tz and body_zones and start_tz not in body_zones:
            named = sorted(body_zones)
            problems.append(
                f"time zone in attachment ({start_tz}) contradicts "
                f"time zone named in body ({', '.join(named)})"
            )
    return problems


def check_calendar_attachments(filenames: list[str],
                               contents: dict[str, str],
                               body: str) -> list[str]:
    """Validate every .ics attachment whose content was supplied.

    Returns one problem string per issue, prefixed with the file name.
    Attachments listed by name only (no content) are skipped — there
    is nothing to validate — and are not reported as problems.
    """
    problems: list[str] = []
    for name in filenames:
        if not name.lower().endswith(".ics"):
            continue
        content = contents.get(name)
        if content is None:
            continue
        for problem in validate_ics(content, body):
            problems.append(f"{name}: {problem}")
    return problems
