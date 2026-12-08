"""Quoting of text in messages, as Go's `%q` does it."""

_SIMPLE_ESCAPES = {
    "\a": "\\a",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
    "\v": "\\v",
    '"': '\\"',
    "\\": "\\\\",
}
_DELETE = 0x7F
_BMP_END = 0x10000
# `sys.argv` carries bytes that are not UTF-8 as these lone surrogates; Go sees the bytes.
_SURROGATE_ESCAPE_FIRST = 0xDC80
_SURROGATE_ESCAPE_LAST = 0xDCFF
_SURROGATE_ESCAPE_OFFSET = 0xDC00


def go_quote(text: str) -> str:
    """Return `text` in double quotes, with the escapes that Go's `%q` uses for it."""
    out = ['"']
    for ch in text:
        code = ord(ch)
        if ch in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[ch])
        elif ch.isprintable():
            out.append(ch)
        elif code < ord(" ") or code == _DELETE:
            out.append(f"\\x{code:02x}")
        elif _SURROGATE_ESCAPE_FIRST <= code <= _SURROGATE_ESCAPE_LAST:
            out.append(f"\\x{code - _SURROGATE_ESCAPE_OFFSET:02x}")
        elif code < _BMP_END:
            out.append(f"\\u{code:04x}")
        else:
            out.append(f"\\U{code:08x}")
    out.append('"')
    return "".join(out)
