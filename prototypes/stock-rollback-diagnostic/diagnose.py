# SPDX-License-Identifier: GPL-2.0-or-later
"""Targeted Windows stock diagnostic; never modifies the core CI gate."""
import argparse
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "unified-install"))
import run as base

STOCK = "vfs.rar"


def inventory(fixture, names):
    return {name: hashlib.sha256((fixture / name).read_bytes()).hexdigest()
            for name in names}


def summarize(before, rollback, fresh):
    keys = ("seek_after_eof", "seek_fresh")
    return {
        "original_strict_payload_match": all(before[k] == rollback[k] for k in keys),
        "rollback_matches_fresh_control": all(rollback[k] == fresh[k] for k in keys),
        "fresh_control_matches_original": all(fresh[k] == before[k] for k in keys),
        "stock_seek_correct": {name: {k: result[k]["exact"] for k in keys}
                               for name, result in (("before", before), ("rollback", rollback),
                                                    ("fresh_control", fresh))},
        "probe_hash_counts": {name: len({p["sha256"] for p in result["fresh_probes"]})
                              for name, result in (("before", before), ("rollback", rollback),
                                                   ("fresh_control", fresh))}
    }


def diagnose(root, installer, native_zip, preindex, report):
    base.require(not root.exists() and not report.exists(), "paths must be fresh")
    report.mkdir(parents=True)
    web = root.parent / (root.name + "-repo")
    web.mkdir()

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(web))) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            fixture, hybrid_zip, _, _, _, _, stock, stock_zip = base.setup_fixture(
                root, installer, native_zip, preindex, web,
                f"http://127.0.0.1:{server.server_port}", True)
            base.require(stock is not None and stock_zip is not None,
                         "expected exact downloaded official stock fixture")
            controller = root / "addons" / base.CONTROL
            (controller / "controller.py").rename(controller / "base_controller.py")
            shutil.copyfile(HERE / "controller.py", controller / "controller.py")
            names = sorted(p.name for p in fixture.iterdir() if p.is_file())
            initial = inventory(fixture, names)
            base.require(len(initial) >= 3, "missing multipart fixture")
            settings = (fixture.parent / "guisettings.xml").read_bytes()
            hashes = {"initial": initial}

            def phase(name):
                result = base.phase(root, fixture, name, report, stock.get("version"))
                hashes[name] = inventory(fixture, names)
                (report / "fixture-hashes.json").write_text(json.dumps(hashes, indent=2))
                base.require(hashes[name] == initial, "fixture bytes changed: " + name)
                return result

            # Reproduce the prior state transitions, without a core/upgrade run.
            phase("stock-install")
            before = phase("stock-baseline-a")
            base.verify_install(root, stock_zip)
            phase("install")
            phase("stock-stage")
            phase("stock-conflict")
            rollback = phase("stock-only")
            base.verify_install(root, stock_zip)
            base.verify_install(root, hybrid_zip)

            # Preserve the old disposable profile; start from a NEW profile
            # while retaining the same absolute fixture and exact media bytes.
            portable = root / "portable_data"
            backup = root / "rollback-profile-backup"
            base.require((root / ".rarturbo-disposable-ci").is_file() and not backup.exists(),
                         "not a fresh disposable profile")
            portable.rename(backup)
            shutil.copytree(backup / "userdata/rarturbo-integration-probe", fixture)
            (fixture.parent / "guisettings.xml").write_bytes(settings)
            phase("stock-fresh-install")
            fresh = phase("stock-fresh-control")
            base.verify_install(root, stock_zip)
            modules = [x["modules"] for x in (before, rollback, fresh)]
            digests = {x[STOCK].get("sha256") for x in modules}
            exact_dll = len(digests) == 1 and None not in digests and all(
                x[STOCK].get("loaded") is True and x[STOCK].get("exact_path") is True
                and x[base.TURBO].get("loaded") is False for x in modules)
            summary = summarize(before, rollback, fresh)
            summary["fixture_unchanged"] = True
            summary["exact_stock_dll_all_three"] = exact_dll
            summary["diagnostic_only"] = True
            (report / "summary.json").write_text(json.dumps(summary, indent=2))
            print(json.dumps(summary), flush=True)
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "installer", "addon", "preindex-source", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    diagnose(*(p.resolve() for p in (a.root, a.installer, a.addon, a.preindex_source, a.report)))
