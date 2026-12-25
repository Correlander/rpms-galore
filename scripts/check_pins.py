#!/usr/bin/env python3
"""Fail if a workflow uses an action that is not pinned to a full commit SHA."""
import re
import sys
from pathlib import Path

bad = []
for wf in Path(".github/workflows").glob("*.yml"):
    for ref in re.findall(r"^\s*(?:- )?uses:\s*(\S+)", wf.read_text(), re.M):
        if not ref.startswith("./") and not re.search(r"@[0-9a-f]{40}$", ref):
            bad.append(f"{wf}: {ref}")
for df in sorted(Path("docker").glob("*.Dockerfile")):
    if "@sha256:" not in df.read_text():
        print(f"warning: {df} is not pinned yet (setup.sh does this)")
if bad:
    sys.exit("unpinned actions:\n" + "\n".join(bad))
print("all actions are pinned")
