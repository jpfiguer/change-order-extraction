"""fetch the public change orders listed in samples/public/manifest.json.

they are public records but not ours to hand out again (several are filled-in aia forms), so
the repo keeps the list and the hashes, and each copy comes from where it is published.
county and school hosts drop scripted clients now and then: a failed download is reported
and skipped, and whatever is missing is left out of the evaluation.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "samples" / "public"
MAX_BYTES = 40 * 1024 * 1024


def fetch(url: str, timeout: float = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "co-extract-eval/0.1", "Accept": "application/pdf,*/*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("larger than expected")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ValueError("not a pdf (a block page, most likely)")
    return data


def main(folder: Path = HERE) -> int:
    entries = json.loads((folder / "manifest.json").read_text())["documents"]
    got = same = 0
    for entry in entries:
        path = folder / f"{entry['id']}.pdf"
        if path.is_file():
            data, how = path.read_bytes(), "already here"
        else:
            try:
                data, how = fetch(entry["url"]), "fetched"
            except Exception as e:  # dns, tls, 403, timeout, a block page: all the same to us
                print(f"{entry['id']}  skipped: {type(e).__name__}: {e}", file=sys.stderr)
                continue
            path.write_bytes(data)
        got += 1
        digest = hashlib.sha256(data).hexdigest()
        if digest.startswith(entry["sha256"]):
            same += 1
            print(f"{entry['id']}  {how}, {len(data) // 1024} KB", file=sys.stderr)
        else:  # the publisher replaced the file: labels may no longer match it
            print(f"{entry['id']}  {how}, but it is not the file that was labelled "
                  f"(sha256 {digest[:16]}, expected {entry['sha256']})", file=sys.stderr)
    print(f"{got} of {len(entries)} documents in {folder.name}/, {same} identical to the labelled copy", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
