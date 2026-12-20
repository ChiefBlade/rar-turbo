# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline migration prototype. Caller must stop Kodi and disable legacy first."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

PREFIX = "rarturbo_preindex_"
DEFAULTS = {
    "enabled": "false", "full_library": "false", "skip_existing": "true",
    "test_limit": "5", "show_progress": "true", "skip_deferred": "true",
    "idle_delay": "15", "test_total": "false", "publish_shared": "false",
    "publish_media": "", "publish_folder": "",
}
DISARM = {"enabled", "full_library", "publish_shared"}
RANGES = {"test_limit": (5, 100, 5), "idle_delay": (0, 120, 5)}
STRINGS = {"publish_media", "publish_folder"}
MAX_SIZE = 4 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    with Path(path).open("rb") as f:
        content = f.read(MAX_SIZE + 1)
    require(len(content) <= MAX_SIZE, "profile file too large")
    return content


def parse(data):
    require(b"<!DOCTYPE" not in data.upper() and b"<!ENTITY" not in data.upper(),
            "unsupported XML declaration")
    root = ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    require(root.tag == "settings" and root.get("version") in {"2", "4"}, "unsupported profile settings format")
    entries = {}
    for item in root.findall("setting"):
        key = item.get("id")
        require(key is not None and key not in entries and len(item) == 0,
                "invalid or duplicate setting")
        entries[key] = item
    return root, entries


def validated(key, value):
    if key in STRINGS:
        require(len(value) <= 4096 and not any(ord(c) < 32 for c in value),
                "invalid publisher path")
    elif key in RANGES:
        low, high, step = RANGES[key]
        require(value.isascii() and value.isdecimal() and len(value) <= 3,
                "invalid integer setting")
        n = int(value)
        require(low <= n <= high and (n - low) % step == 0, "integer outside declared range")
        value = str(n)
    else:
        require(value in ("true", "false"), "invalid boolean setting")
    return value


def plan(native, legacy, source_version, target_version):
    native, legacy = Path(native), Path(legacy)
    require(native.resolve() != legacy.resolve(), "profiles must be distinct")
    require(source_version and target_version and source_version != target_version,
            "migration needs a new package version")
    n, l = read(native / "settings.xml"), read(legacy / "settings.xml")
    _, ne = parse(n)
    _, le = parse(l)
    require("rarturbo_enabled" in ne, "native settings missing")
    require(not any(k.startswith(PREFIX) for k in ne), "worker settings already present")
    require(set(le) <= set(DEFAULTS), "unrecognized legacy setting; review required")
    values = {k: validated(k, (le[k].text or "") if k in le else default)
              for k, default in DEFAULTS.items()}
    journal = legacy / "retry-turbo-v1.json"
    existing = native / "retry-turbo-v1.json"
    require(not existing.exists(), "target journal already exists")
    # Namespace is the native addon version, not Preindex version.
    # Do NOT rebase old cooldowns onto a different version.
    retry = None
    if journal.exists():
        retry = digest(read(journal))
    return {"schema": 1, "source_version": source_version, "target_version": target_version,
            "native_sha256": digest(n), "legacy_sha256": digest(l),
            "legacy_retry_sha256": retry, "retry_policy": "retain_legacy_not_imported",
            "legacy_values": values,
            "worker_values": {PREFIX + k: ("false" if k in DISARM else v)
                              for k, v in values.items()}}


def atomic_write(path, data):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "expected existing regular settings file")
    fd, temp = tempfile.mkstemp(prefix=".rarturbo-migration-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def apply(native, legacy, backup, approved):
    native, legacy, backup = map(Path, (native, legacy, backup))
    require(plan(native, legacy, approved["source_version"], approved["target_version"]) == approved,
            "profile changed since plan or plan invalid")
    original = read(native / "settings.xml")
    legacy_original = read(legacy / "settings.xml")
    retry_path = legacy / "retry-turbo-v1.json"
    retry_original = read(retry_path) if retry_path.exists() else None
    require(digest(original) == approved["native_sha256"] and
            digest(legacy_original) == approved["legacy_sha256"] and
            (digest(retry_original) if retry_original is not None else None) == approved["legacy_retry_sha256"],
            "profile changed since plan")
    root, _ = parse(original)
    for k, v in approved["worker_values"].items():
        ET.SubElement(root, "setting", id=k).text = v
    # Backup first; refuse to overwrite a previously used backup directory.
    backup.mkdir(parents=False, exist_ok=False)
    snapshots = {"native-settings-original.xml": original,
                 "legacy-settings-original.xml": legacy_original,
                 "approved-plan.json": json.dumps(approved, indent=2).encode("utf-8")}
    if retry_original is not None:
        snapshots["legacy-retry-original.json"] = retry_original
    for name, data in snapshots.items():
        path = backup / name
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        require(path.read_bytes() == data, "backup verification failed")
    # Confirm the source still matches after the backup, before changing it.
    require(plan(native, legacy, approved["source_version"], approved["target_version"]) == approved,
            "profile changed during backup")
    atomic_write(native / "settings.xml", ET.tostring(root, encoding="utf-8", xml_declaration=True))


def rollback(native, backup):
    """Remove only unmodified migrated keys; preserve subsequent native edits."""
    native, backup = Path(native), Path(backup)
    approved = json.loads(read(backup / "approved-plan.json"))
    require(approved["schema"] == 1 and
            digest(read(backup / "native-settings-original.xml")) == approved["native_sha256"],
            "invalid migration backup")
    path = native / "settings.xml"
    root, entries = parse(read(path))
    expected = approved["worker_values"]
    require(set(expected) == {PREFIX + k for k in DEFAULTS}, "invalid migration key set")
    require(set(k for k in entries if k.startswith(PREFIX)) <= set(expected),
            "new worker keys; review before rollback")
    for k, v in expected.items():
        key = k[len(PREFIX):]
        if k not in entries:
            require(v == DEFAULTS[key], "migrated value missing; review before rollback")
        else:
            require(validated(key, entries[k].text or "") == v,
                    "migrated setting changed; review before rollback")
            root.remove(entries[k])
    atomic_write(path, ET.tostring(root, encoding="utf-8", xml_declaration=True))
