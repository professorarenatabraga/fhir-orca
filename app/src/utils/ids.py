# app/src/utils/ids.py
import urllib.parse
import re

_SESS_RE = re.compile(r"(sess_[0-9a-fA-F-]{36})")

def _multi_unquote(s: str, max_rounds: int = 3) -> str:
    prev = s
    for _ in range(max_rounds):
        cur = urllib.parse.unquote(prev)
        if cur == prev:
            break
        prev = cur
    return prev

def canonical_session_id(s: str) -> str:
    if not s:
        return ""

    s = _multi_unquote(s)
    s = s.strip().strip('"').strip("'")
    s = re.sub(r"[\u00A0\u200B-\u200D\u2060\uFEFF]", "", s)
    m = _SESS_RE.search(s)
    if m:
        return m.group(1)
    return s
