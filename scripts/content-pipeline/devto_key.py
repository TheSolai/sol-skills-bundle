"""Canonical dev.to API key resolution.

Resolution order:
  1. ~/.openclaw/workspace/secrets/devto-api-key.txt  (canonical secret)
  2. $DEVTO_API_KEY                                     (explicit override)
  3. empty string                                       (caller must handle)

The key is NEVER hardcoded in a tracked file. A hardcoded key is committed
by ordinary automation, published to a public repository, and cannot be
revoked by deleting the file -- only by rotating the credential.
"""

import os
from pathlib import Path

SECRET_FILE = Path.home() / ".openclaw/workspace/secrets/devto-api-key.txt"


def load_devto_key() -> str:
    try:
        value = SECRET_FILE.read_text().strip()
    except OSError:
        value = ""
    if value:
        return value
    return (os.environ.get("DEVTO_API_KEY") or "").strip()
