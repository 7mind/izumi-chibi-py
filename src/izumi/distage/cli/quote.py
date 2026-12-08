"""Quoting of text in messages.

The rule does not consult Unicode tables, so a message is the same on every interpreter. For ASCII
text it equals Go's `%q`.

- A double quote and a backslash are escaped with a backslash.
- `\\a \\b \\f \\n \\r \\t \\v` are written with Go's short escapes.
- Every other control character, U+0000..U+001F and U+007F..U+009F, is written as `\\xNN` below
  U+0080 and as `\\u00NN` from U+0080.
- A lone surrogate U+DC80..U+DCFF, how Python carries the bytes of `sys.argv` that are not UTF-8,
  is written as `\\xNN` of the byte it stands for; any other lone surrogate as `\\uNNNN`.
- Every other character is written as it is.
"""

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
_ASCII_END = 0x80
_C1_END = 0xA0
_DELETE = 0x7F
_SPACE = 0x20
_SURROGATES_FIRST = 0xD800
_SURROGATES_LAST = 0xDFFF
_SURROGATE_ESCAPE_FIRST = 0xDC80
_SURROGATE_ESCAPE_LAST = 0xDCFF
_SURROGATE_ESCAPE_OFFSET = 0xDC00


def quote(text: str) -> str:
    """Return `text` in double quotes, with the escapes of the rule in the module docstring."""
    out = ['"']
    for ch in text:
        code = ord(ch)
        if ch in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[ch])
        elif code < _SPACE or code == _DELETE:
            out.append(f"\\x{code:02x}")
        elif _ASCII_END <= code < _C1_END:
            out.append(f"\\u{code:04x}")
        elif _SURROGATE_ESCAPE_FIRST <= code <= _SURROGATE_ESCAPE_LAST:
            out.append(f"\\x{code - _SURROGATE_ESCAPE_OFFSET:02x}")
        elif _SURROGATES_FIRST <= code <= _SURROGATES_LAST:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)
