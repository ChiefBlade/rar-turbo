# SPDX-License-Identifier: GPL-2.0-or-later
"""Inert unless the disposable test profile contains an explicit fixture marker."""
import json
import os
from pathlib import Path
from urllib.parse import quote, unquote

import xbmc
import xbmcaddon
import xbmcvfs

PROVIDER = "vfs.rar.turbo"
CONTROL = "service.rarturbo.integrationprobe"
FLAG = "rarturbo_probe_flag"

def run():
    base = Path(xbmcvfs.translatePath("special://profile/")) / "rarturbo-integration-probe"
    marker = base / "fixture.json"
    if not marker.is_file():
        return
    config = json.loads(marker.read_text(encoding="utf-8"))
    if (config.get("schema") != 1 or config.get("mode") not in ("control", "hybrid")
            or config.get("phase") not in ((1, 2, 3, 4) if config.get("real_preindex") else (1, 2))):
        return
    result = {"phase": config["phase"], "mode": config["mode"], "ok": False}
    try:
        # Distinguish the self-context of the integrated service from an
        # external service. Settings must always belong to the native provider.
        self_addon = xbmcaddon.Addon()
        expected_self = PROVIDER if config["mode"] == "hybrid" else CONTROL
        if self_addon.getAddonInfo("id") != expected_self:
            raise RuntimeError("incorrect service context")
        result["self_id"] = expected_self
        if not xbmc.getCondVisibility("System.AddonIsEnabled(" + PROVIDER + ")"):
            raise RuntimeError("native provider disabled")
        native = xbmcaddon.Addon(PROVIDER)
        if not native.getSettingBool("rarturbo_enabled"):
            raise RuntimeError("Turbo not enabled in synthetic profile")
        phase = config["phase"]
        # The same addon settings should be available from both API contexts.
        prior = native.getSettingBool(FLAG)
        if phase == 1 and prior or phase >= 2 and not prior:
            raise RuntimeError("setting persistence mismatch")
        if config["mode"] == "hybrid" and self_addon.getSettingBool(FLAG) != prior:
            raise RuntimeError("self settings differ")
        result["prior_flag"] = prior
        if config.get("real_preindex"):
            # The external probe must not quit before the actual bundled
            # worker has initialized and, in phase 2, completed an empty pass.
            monitor = xbmc.Monitor()
            log = Path(xbmcvfs.translatePath("special://logpath/")) / "kodi.log"
            expected_pass = "RAR Turbo preindex: attempted=0 " if phase in (2, 4) else "RAR Turbo preindex: attempted=1 listed=1 "
            for _ in range(60):
                try:
                    output = log.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    output = ""
                if ("RAR Turbo integrated preindex: service ready" in output and
                        (phase == 1 or expected_pass in output) and
                        (phase != 4 or "endpoint_unchanged=1 endpoint_changed_or_unknown=0" in output)):
                    break
                if monitor.waitForAbort(1):
                    raise RuntimeError("Kodi aborted before worker initialized")
            else:
                raise RuntimeError("Actual Preindex worker did not reach expected state")
            result["preindex_service_ready"] = True
            result["preindex_empty_pass"] = phase == 2
            if phase == 3:
                profile = Path(xbmcvfs.translatePath(native.getAddonInfo("profile")))
                # No listing by this probe has occurred yet in this phase.
                result["preindex_created_rti"] = len(list((profile / "rarturbo-index").glob("*.rti")))
                if result["preindex_created_rti"] != 1:
                    raise RuntimeError("Actual worker did not create an RTI before playback")
                # This disposable database contains a single synthetic path.
                rpc = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc":"2.0", "id":1,
                    "method":"VideoLibrary.GetMovies", "params":{"properties":["file"]}})))
                movie = rpc["result"]["movies"][0]["file"]
                archive = unquote(movie[6:].partition("/")[0])
                native_record = next((profile / "rarturbo-index").glob("*.rti"))
                def key(value):
                    h = 14695981039346656037
                    for b in value.encode("utf-8"):
                        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
                    return str(h) + ".rti"
                candidates = {"decoded":archive, "slashes":archive.replace(chr(92), "/"),
                              "fixture":str(base / "fixture.rar"), "fixture_slashes":(base / "fixture.rar").as_posix()}
                result["synthetic_library_url"] = movie
                result["native_identity_matches"] = [name for name, value in candidates.items() if key(value)==native_record.name]
                data = native_record.read_bytes()
                size = int.from_bytes(data[4:12], "little")
                result["native_record_archive"] = data[12:12+size].decode("utf-8")
                # Expose only counters, not the full log.
                result["preindex_pass"] = next(line.split("RAR Turbo preindex: ", 1)[1]
                    for line in output.splitlines() if expected_pass in line)
                if "created=1 updated=0 existing=0 no_matching_record=0" not in result["preindex_pass"]:
                    raise RuntimeError("Worker did not recognize freshly generated RTI")
            if phase == 4:
                result["preindex_reused_unchanged"] = True
        # Read only a synthetic archive created by the harness. No media
        # database queries, network shares, server, or real library.
        root = "rar://" + quote(str(base / "fixture.rar"), safe="") + "/"
        _, files = xbmcvfs.listdir(root)
        if "movie.bin" not in files:
            raise RuntimeError("native RAR listing failed")
        result["listing"] = True
        reference = (base / "movie.bin").read_bytes()
        handle = xbmcvfs.File(root + "movie.bin")
        try:
            actual = bytearray()
            while len(actual) < len(reference):
                chunk = handle.readBytes(min(8192, len(reference) - len(actual)))
                if not chunk:
                    break
                actual.extend(chunk)
            if actual != reference or handle.readBytes(1):
                raise RuntimeError("native RAR byte comparison failed")
        finally:
            handle.close()
        result["read_bytes"] = len(actual)
        profile = Path(xbmcvfs.translatePath(native.getAddonInfo("profile")))
        result["rti_count"] = len(list((profile / "rarturbo-index").glob("*.rti")))
        if result["rti_count"] == 0:
            raise RuntimeError("no local Turbo index from synthetic archive")
        if phase == 1:
            writer = self_addon if config["mode"] == "hybrid" else native
            if not writer.setSettingBool(FLAG, True):
                raise RuntimeError("setting write failed")
            if not xbmcaddon.Addon(PROVIDER).getSettingBool(FLAG):
                raise RuntimeError("new native settings view did not see write")
        result["ok"] = True
    except Exception as exc:
        # Synthetic data only. Keep the report concise.
        result["error"] = str(exc)
    finally:
        path = base / "result.json"
        tmp = base / "result.tmp"
        tmp.write_text(json.dumps(result), encoding="utf-8")
        os.replace(tmp, path)
        xbmc.log("RAR Turbo integration probe " + json.dumps(result), xbmc.LOGINFO)
        # Only the explicit disposable fixture marker reaches this point.
        xbmc.executebuiltin("Quit")

if __name__ == "__main__":
    run()
