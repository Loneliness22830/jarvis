"""Ділить текст на речення для голосу. Окремо, щоб розмова не залежала від звукових бібліотек."""
import re

_END = re.compile(r"(?<=[.!?…])[\"»”)]*\s+|\n+")
_ABBR = re.compile(r"(?:\b(?:р|рр|ст|м|вул|ім|т|д|п|див|напр|грн|тис|млн|млрд|проф|св|о|н)|\b[А-ЯІЇЄҐ])\.$", re.I)


def split_ready(buf, eager=False):
    """-> (готові речення, залишок, який ще дописується). eager: перший шматок можна віддати вже після коми, щоб голос не чекав."""
    out, pos = [], 0
    for m in _END.finditer(buf):
        part = buf[pos:m.end()].strip()
        if "\n" not in m.group() and (_ABBR.search(part) or len(part) < 3):
            continue
        if part:
            out.append(part)
        pos = m.end()
    if eager and not out and (m := re.match(r"[^:]{28,}?[,;](?=\s)|[^:]{28,}?(?=\s[—–-]\s)", buf)):
        return [m[0].strip()], buf[m.end():]
    return out, buf[pos:]
