"""Write result files safely."""

from __future__ import annotations

import os
from pathlib import Path


def write_private(path: Path, text: str) -> None:
    """Write a file that only this user account can read, all of it or none of it.

    The text goes to a new file that is then swapped in, so a crash can't leave half a file behind.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.unlink(missing_ok=True)
    # O_EXCL refuses to follow a link that someone put in the way. 0o600: only this account.
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(descriptor, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(temporary, path)
