"""Split one line of G-code into words."""

import re
from typing import NamedTuple

# Letter, optional spaces, number. Spaces inside a number are rejected.
WORD = re.compile(r"\s*([A-Z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*")


class Word(NamedTuple):
    letter: str
    value: float
    decimal: bool  # written with a decimal point (matters for G4 P)

    @property
    def code(self) -> str:
        """Normalized name: G01 -> "G1", G54.1 -> "G54.1"."""
        return f"{self.letter}{self.value:g}"


def strip_comments(line: str) -> str:
    """Remove `( )` and `;` comments. Raise ValueError on unbalanced parentheses."""
    code, inside = [], False
    for char in line:
        if inside:
            if char == "(":
                raise ValueError("nested comment")
            inside = char != ")"
        elif char == "(":
            inside = True
            code.append(" ")
        elif char == ")":
            raise ValueError("')' without '('")
        elif char == ";":
            break
        else:
            code.append(char)
    if inside:
        raise ValueError("unclosed comment")
    return "".join(code).strip()


def split_words(code: str) -> list[Word]:
    """Parse comment-free code. Raise ValueError if any part is not a word."""
    code = code.upper()
    words, pos = [], 0
    while pos < len(code):
        match = WORD.match(code, pos)
        if not match:
            raise ValueError(f"cannot parse {code[pos:]!r}")
        letter, number = match.groups()
        words.append(Word(letter, float(number), "." in number))
        pos = match.end()
    return words
