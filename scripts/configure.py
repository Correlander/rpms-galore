#!/usr/bin/env python3
"""Small config editor used by the shell scripts (keeps comments intact)."""
import json
import re
import sys
from pathlib import Path


def set_value(path, key, value):
    text = Path(path).read_text()
    rendered = json.dumps(value)  # valid TOML for strings, ints and booleans
    new, n = re.subn(rf"^{re.escape(key)} = (\"[^\"]*\"|[^#\n]*?)(\s*#.*)?$",
                     lambda m: f"{key} = {rendered}{m.group(2) or ''}", text, count=1, flags=re.M)
    if n != 1:
        sys.exit(f"{path}: key {key} not found")
    Path(path).write_text(new)


def readme_fingerprints(lines):
    path = Path("README.md")
    block = "<!-- fingerprints:start -->\n" + "\n".join(lines) + "\n<!-- fingerprints:end -->"
    path.write_text(re.sub(r"<!-- fingerprints:start -->.*?<!-- fingerprints:end -->",
                           lambda _: block, path.read_text(), flags=re.S))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "str":
        set_value(args[0], args[1], args[2])
    elif cmd == "bool":
        set_value(args[0], args[1], args[2] == "true")
    elif cmd == "int":
        set_value(args[0], args[1], int(args[2]))
    elif cmd == "readme":
        readme_fingerprints(args)
    else:
        sys.exit("unknown command")
