# SPDX-License-Identifier: GPL-2.0-or-later
"""Local advisory retry journal; never stores URLs, paths or credentials."""
import hashlib
import json
import math
import os
import re
import time
from urllib.parse import unquote

# No matching record is not proof of an unsupported archive.
COOLDOWN = {"no_matching_record": 86400, "empty_or_failed": 900, "unconfirmed": 900}
MAX_ENTRIES = 20000
MAX_BYTES = 4 * 1024 * 1024


class RetryJournal:
    def __init__(self, path, namespace, clock=time.time):
        self.path = path
        self.namespace = str(namespace)
        self.clock = clock
        self.entries = {}
        if path:
            try:
                with open(path, "rb") as f:
                    data = json.loads(f.read(MAX_BYTES + 1))
                if data.get("schema") != 1 or data.get("namespace") != self.namespace:
                    return
                entries = data["entries"]
                if not isinstance(entries, dict) or len(entries) > MAX_ENTRIES:
                    return
                now = self.clock()
                for key, value in entries.items():
                    if (re.fullmatch(r"[a-f0-9]{64}", key) and isinstance(value, list)
                            and len(value) == 2 and isinstance(value[0], str)
                            and value[0] in COOLDOWN
                            and type(value[1]) in (int, float) and math.isfinite(value[1])
                            and now < value[1] <= now + COOLDOWN[value[0]]):
                        self.entries[key] = value
            except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
                pass

    @staticmethod
    def key(root):
        return hashlib.sha256(unquote(root).encode("utf-8")).hexdigest()

    def deferred(self, root):
        value = self.entries.get(self.key(root))
        return value is not None and self.clock() < value[1] <= self.clock() + COOLDOWN[value[0]]

    def observe(self, root, outcome):
        key = self.key(root)
        now = self.clock()
        if outcome in COOLDOWN:
            self.entries[key] = [outcome, now + COOLDOWN[outcome]]
        elif key in self.entries:
            del self.entries[key]
        else:
            return
        self.entries = {k: v for k, v in self.entries.items() if now < v[1] <= now + COOLDOWN[v[0]]}
        if len(self.entries) > MAX_ENTRIES:
            self.entries = dict(sorted(self.entries.items(), key=lambda item: item[1][1])[-MAX_ENTRIES:])
        self.save()

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"schema": 1, "namespace": self.namespace, "entries": self.entries},
                          f, separators=(",", ":"), allow_nan=False)
            os.replace(tmp, self.path)
        except (OSError, ValueError):
            try:
                os.unlink(tmp)
            except OSError:
                pass
