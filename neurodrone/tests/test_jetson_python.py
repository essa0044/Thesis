"""The Jetson has Python 3.10; this computer a newer one. Things that only newer versions understand must not get in."""
import ast
import glob
import io
import os
import sys
import tokenize

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
FILES = sorted(glob.glob(os.path.join(ROOT, "neurodrone", "neurodrone", "*.py")) + glob.glob(os.path.join(ROOT, "neurodrone", "scripts", "*.py"))
               + glob.glob(os.path.join(ROOT, "jetson", "**", "*.py"), recursive=True))


def f_string_faults(src):
    """Before Python 3.12 an f-string must not contain its own kind of quote or a backslash inside the braces."""
    if sys.version_info < (3, 12):
        return []
    out, stack = [], []
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        name = tokenize.tok_name[t.type]
        if name == "FSTRING_START":
            if stack and t.string.lstrip("rRfFbBuU") == stack[-1]:
                out.append((t.start[0], t.line.strip()[:80]))
            stack.append(t.string.lstrip("rRfFbBuU"))
        elif name == "FSTRING_END":
            stack.pop()
        elif name == "STRING" and stack:
            q = t.string.lstrip("rRfFbBuU")
            if q[0] == stack[-1][0] and len(stack[-1]) == 1 or "\\" in t.string:
                out.append((t.start[0], t.line.strip()[:80]))
    return out


@pytest.mark.parametrize("path", FILES, ids=[os.path.relpath(f, ROOT) for f in FILES])
def test_python_3_10_understands_it(path):
    src = open(path, encoding="utf-8").read()
    ast.parse(src, feature_version=(3, 10))
    assert f_string_faults(src) == []
    for name in ("asyncio.timeout(", "asyncio.TaskGroup", "ExceptionGroup", "tomllib", "typing import Self", "datetime.UTC", "StrEnum"):
        assert name not in src


def test_the_check_itself():
    if sys.version_info >= (3, 12):
        assert f_string_faults('x = f"{d["a"]}"\n') and f_string_faults("x = f\"{'\\n'.join(a)}\"\n") and not f_string_faults("x = f\"{d['a']}\"\n")
