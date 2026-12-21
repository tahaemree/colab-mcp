"""Compact log pages and parse FFmpeg's stderr and -progress formats."""

import re
from itertools import groupby


def seconds(value):
    h, m, s = value.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def summary(text, duration=None):
    def last(pattern):
        matches = re.findall(pattern, text)
        return matches[-1] if matches else None

    result = {}
    stamp = last(r"(?:out_|\b)time=\s*(\d+:\d+:\d+(?:\.\d+)?)")
    total = last(r"Duration:\s*(\d+:\d+:\d+(?:\.\d+)?)")
    duration = duration or (seconds(total) if total else None)
    for key in ("fps", "speed", "frame"):
        value = last(rf"\b{key}=\s*(\d+(?:\.\d+)?)")
        if value:
            result[key] = float(value)
    if stamp:
        elapsed = seconds(stamp)
        result["encoded_seconds"] = elapsed
        if duration:
            result["percent"] = min(100, round(100 * elapsed / duration, 2))
            if result.get("speed"):
                result["eta_seconds"] = round(
                    max(0, duration - elapsed) / result["speed"], 1
                )
    if re.search(r"(?m)^progress=end\s*$", text):
        result.update(percent=100.0, eta_seconds=0.0, progress_end=True)
    return result


def compact(text, issues_only):
    rows = []
    for line, items in groupby(text.splitlines()):
        if issues_only and not re.search(
            r"error|warn|fail|fatal|exception|traceback|critical", line, re.IGNORECASE
        ):
            continue
        count = sum(1 for _ in items)
        rows.append(line + (f" [x{count}]" if count > 1 else ""))
    return "\n".join(rows)
