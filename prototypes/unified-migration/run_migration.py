# SPDX-License-Identifier: GPL-2.0-or-later
"""Use the pinned installation fixture, adding only migration/rollback phases."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import threading
import time
import hashlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "unified-install"))
import run as b
import migration as m

NATIVE = "22.0.5.6000"
HYBRID = "22.0.5.6001"
ROLLBACK = "22.0.5.6003"


def native_values(path):
    _, entries = m.parse(m.read(path))
    return {k: v.text or "" for k, v in entries.items() if not k.startswith(m.PREFIX)}



def update_rules(root):
    # Kodi is stopped between phases. Read only the disposable Addons DB.
    b.require((root / ".rarturbo-disposable-ci").is_file(), "not disposable Kodi")
    dbs = list((root / "portable_data" / "userdata" / "Database").glob("Addons*.db"))
    b.require(len(dbs) == 1, "expected one disposable Addons DB")
    with sqlite3.connect(dbs[0].resolve().as_uri() + "?mode=ro", uri=True) as db:
        return [r[0] for r in db.execute(
            "SELECT updateRule FROM update_rules WHERE addonID = ? ORDER BY updateRule", (b.TURBO,))]


def run(root, installer, native_zip, preindex, report):
    b.require(not root.exists() and not report.exists(), "paths must be fresh")
    report.mkdir(parents=True)
    web = root.parent / (root.name + "-repo")
    web.mkdir()

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(web))) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            fixture, hybrid_zip, _, _, legacy, legacy_zip, _, _ = b.setup_fixture(
                root, installer, native_zip, preindex, web, f"http://127.0.0.1:{server.server_port}", False)
            b.require((root / ".rarturbo-disposable-ci").is_file(), "not disposable Kodi")
            ctrl = root / "addons" / b.CONTROL
            (ctrl / "controller.py").rename(ctrl / "base_controller.py")
            shutil.copyfile(HERE / "controller.py", ctrl / "controller.py")
            native_source = root / "native-source" / b.TURBO
            native, baseline_zip = b.package(native_source, web, NATIVE)
            restored, restored_zip = b.package(native_source, web, ROLLBACK)
            import zipfile
            import xml.etree.ElementTree as ET
            with zipfile.ZipFile(hybrid_zip) as z:
                hybrid = ET.fromstring(z.read(b.TURBO + "/addon.xml"))
            b.publish(web, [native, legacy])
            def phase(name):
                return b.phase(root, fixture, name, report)
            phase("migration-install")
            b.verify_install(root, baseline_zip)
            b.verify_install(root, legacy_zip)
            baseline = phase("migration-baseline")
            data = fixture.parent / "addon_data"
            n, l = data / b.TURBO, data / b.LEGACY
            legacy_settings = m.read(l / "settings.xml")
            retry = l / "retry-turbo-v1.json"
            b.require(not retry.exists(), "unexpected preexisting synthetic retry journal")
            retry.write_text(json.dumps({"schema": 1, "namespace": NATIVE, "entries":
                {hashlib.sha256(b"synthetic fixture").hexdigest(): ["unconfirmed", time.time() + 600]}}),
                encoding="utf-8")
            retry_before = m.read(retry)
            old_values = native_values(n / "settings.xml")
            backup = root / "migration-backup"
            approved = m.plan(n, l, NATIVE, HYBRID)
            m.apply(n, l, backup, approved)
            b.require(native_values(n / "settings.xml") == old_values, "migration modified native values")
            b.publish(web, [hybrid, legacy])
            upgraded = phase("migration-hybrid")
            b.verify_install(root, hybrid_zip)
            b.require(m.read(l / "settings.xml") == legacy_settings and m.read(retry) == retry_before,
                      "migration changed legacy settings or retry journal")
            b.require(not (n / "retry-turbo-v1.json").exists(), "old retry state imported")
            b.require(upgraded["rti_sha256"] == baseline["rti_sha256"], "RTI changed after upgrade")
            rules = update_rules(root)
            (report / "rollback-update-rules.json").write_text(json.dumps({"before": rules}))
            # PIN_OLD_VERSION=2 in pinned Kodi RC2. Never clear user/other rules.
            b.require(rules == [2], f"expected only Kodi version pin, got {rules}")
            # Offline removal of the migrated keys while hybrid remains disarmed.
            m.rollback(n, backup)
            b.require(native_values(n / "settings.xml") == old_values, "native settings changed")
            b.publish(web, [restored, legacy])
            phase("migration-rollback")
            b.verify_install(root, restored_zip)
            after = update_rules(root)
            (report / "rollback-update-rules.json").write_text(json.dumps({"before": rules, "after": after}))
            b.require(not after, f"rollback left update rules: {after}")
            final = phase("migration-final")
            b.require(final["rti_sha256"] == baseline["rti_sha256"], "RTI changed after rollback")
            b.require(m.read(retry) == retry_before, "legacy journal changed")
            b.require(native_values(n / "settings.xml") == old_values, "native values changed after rollback")
            result = {"migration_verified": True, "rollback_native_only_forward_update_verified": True,
                      "legacy_profile_preserved": True, "retry_retained_not_imported": True,
                      "native_rti_unchanged": True, "native_settings_preserved": True}
            (report / "summary.json").write_text(json.dumps(result, indent=2))
            print(json.dumps(result), flush=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "installer", "addon", "preindex-source", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    run(*(p.resolve() for p in (a.root, a.installer, a.addon, a.preindex_source, a.report)))
