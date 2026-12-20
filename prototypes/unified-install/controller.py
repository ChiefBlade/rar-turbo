# SPDX-License-Identifier: GPL-2.0-or-later
"""Independent CI-only controller; never included in the hybrid ZIP."""
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import quote

import xbmc
import xbmcaddon
import xbmcvfs

TURBO = "vfs.rar.turbo"
LEGACY = "service.rarturbo.preindex"
STOCK = "vfs.rar"
REPO = "repository.rarturbo.installtest"
READY = "RAR Turbo integrated preindex: service ready"
PASS = "RAR Turbo preindex: attempted="
STOP = "CServiceAddonManager: stopping " + TURBO
BASE = Path(xbmcvfs.translatePath("special://profile/")) / "rarturbo-integration-probe"
LOG = Path(xbmcvfs.translatePath("special://logpath/")) / "kodi.log"
MONITOR = xbmc.Monitor()


def require(value, message):
    if not value:
        raise RuntimeError(message)


def wait_for(predicate, message, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        if MONITOR.waitForAbort(0.25):
            raise RuntimeError("Kodi aborted: " + message)
    raise RuntimeError(message)


def log():
    try:
        return LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def rpc(method, **params):
    response = json.loads(xbmc.executeJSONRPC(json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    return response


def result(method, **params):
    response = rpc(method, **params)
    require("result" in response, method + " failed: " + str(response.get("error")))
    return response["result"]


def details(addon):
    response = rpc("Addons.GetAddonDetails", addonid=addon,
                   properties=["enabled", "version", "path"])
    return response.get("result", {}).get("addon")


def enabled(addon):
    return bool((details(addon) or {}).get("enabled"))


def set_enabled(addon, value):
    result("Addons.SetAddonEnabled", addonid=addon, enabled=value)
    wait_for(lambda: enabled(addon) == value, "enable state mismatch: " + addon)


def install(addon, version):
    require(details(addon) is None, "target already installed: " + addon)
    def available():
        data = result("Addons.GetAddons", installed=False, properties=["version"])
        return any(a["addonid"] == addon and a["version"] == version
                   for a in data.get("addons", []))
    wait_for(available, "repository has no installable " + addon)
    xbmc.executebuiltin("InstallAddon(" + addon + ")")
    wait_for(lambda: xbmc.getCondVisibility("Window.IsActive(10100)"),
             "Kodi did not show install confirmation: " + addon)
    # This is the documented Kodi confirmation window, in a disposable
    # profile only, for the single explicitly requested local test addon.
    xbmc.executebuiltin("SendClick(10100,11)")
    wait_for(lambda: (details(addon) or {}).get("version") == version,
             "Kodi repository install did not complete: " + addon)
    if not enabled(addon):
        set_enabled(addon, True)
    wait_for(lambda: enabled(addon), "installed addon not enabled: " + addon)


def archive_read(expect_index):
    # Same synthetic multipart Stored fixture/byte gate as the bundled probe.
    root = "rar://" + quote(str(BASE / "fixture.rar"), safe="") + "/"
    _, files = xbmcvfs.listdir(root)
    require("movie.bin" in files, "RAR listing failed")
    reference = (BASE / "movie.bin").read_bytes()
    handle = xbmcvfs.File(root + "movie.bin")
    try:
        actual = bytearray()
        while len(actual) < len(reference):
            chunk = handle.readBytes(min(8192, len(reference) - len(actual)))
            if not chunk:
                break
            actual.extend(chunk)
        require(actual == reference and not handle.readBytes(1), "RAR bytes/EOF differ")
        position = handle.seek(100123, 0)
        seek_data = handle.readBytes(1234) if position == 100123 else b""
        seek = {"position": position, "read_bytes": len(seek_data),
                "exact": seek_data == reference[100123:101357],
                "sha256": hashlib.sha256(seek_data).hexdigest()}
        if expect_index:
            require(position == 100123 and seek["exact"], "Turbo seek bytes differ")
    finally:
        handle.close()
    # Test the original provider from a fresh handle as well as after EOF.
    # An upstream discrepancy is evidence, not silently counted as success.
    if not expect_index:
        handle = xbmcvfs.File(root + "movie.bin")
        try:
            position = handle.seek(100123, 0)
            fresh_data = handle.readBytes(1234) if position == 100123 else b""
            fresh_seek = {"position": position, "read_bytes": len(fresh_data),
                          "exact": fresh_data == reference[100123:101357],
                          "sha256": hashlib.sha256(fresh_data).hexdigest()}
        finally:
            handle.close()
    indexes = list((Path(xbmcvfs.translatePath("special://profile/")) /
                    "addon_data" / TURBO / "rarturbo-index").glob("*.rti"))
    if expect_index:
        require(len(indexes) == 1, "expected exactly one native RTI")
        require(indexes[0].read_bytes().startswith(b"RTI1"), "invalid RTI header")
    report = {"read_bytes": len(actual), "seek_bytes": len(seek_data),
              "rti_sha256": [hashlib.sha256(p.read_bytes()).hexdigest() for p in indexes]}
    if not expect_index:
        report.update({"seek_after_eof": seek, "seek_fresh": fresh_seek})
    return report


def setting(addon, key, value):
    require(addon.setSettingBool(key, value), "could not set " + key)
    require(addon.getSettingBool(key) == value, "setting readback: " + key)


def no_pass(duration=16):
    before = log().count(PASS)
    require(not MONITOR.waitForAbort(duration), "Kodi aborted during standby check")
    require(log().count(PASS) == before, "worker pass occurred during standby")


def run(config, report):
    phase = config["phase"]
    first, second = config["versions"]
    require(enabled(REPO) and not enabled("repository.xbmc.org"), "test repository isolation")
    if phase == "stock-install":
        require(details(TURBO) is None and details(LEGACY) is None, "not a clean stock baseline")
        if details(STOCK) is None:
            xbmc.executebuiltin("UpdateAddonRepos")
            install(STOCK, config["stock_version"])
        elif not enabled(STOCK):
            set_enabled(STOCK, True)
    elif phase in ("stock-baseline-a", "stock-baseline-b"):
        require(details(TURBO) is None and details(LEGACY) is None and enabled(STOCK),
                "not a clean stock baseline")
        report.update(archive_read(False))
        require(not report["rti_sha256"], "unexpected Turbo RTI in stock-only baseline")
    elif phase == "install":
        require(details(TURBO) is None and details(LEGACY) is None, "preinstalled test target")
        report["stock_available"] = details(STOCK) is not None
        if enabled(STOCK):
            set_enabled(STOCK, False)
        xbmc.executebuiltin("UpdateAddonRepos")
        install(TURBO, first)
        wait_for(lambda: READY in log(), "installed hybrid service did not start")
        native = xbmcaddon.Addon(TURBO)
        require(not native.getSettingBool("rarturbo_preindex_enabled"), "unsafe worker default")
        no_pass()
        stop_count, ready_count = log().count(STOP), log().count(READY)
        set_enabled(TURBO, False)
        wait_for(lambda: log().count(STOP) > stop_count, "service manager did not stop hybrid")
        set_enabled(TURBO, True)
        wait_for(lambda: log().count(READY) > ready_count, "hybrid did not restart on enable")
        native = xbmcaddon.Addon(TURBO)
        setting(native, "rarturbo_enabled", True)
        setting(native, "rarturbo_shared", False)
        setting(native, "rarturbo_preindex_full_library", True)
        setting(native, "rarturbo_preindex_show_progress", False)
        require(native.setSettingInt("rarturbo_preindex_idle_delay", 0), "idle setting")
        setting(native, "rarturbo_preindex_enabled", True)
        report["enable_disable_reenable"] = True
    elif phase in ("restart", "upgrade"):
        if phase == "upgrade":
            require((details(TURBO) or {}).get("version") == first, "first version not installed")
            # Only the loopback repository is enabled. Normal Kodi updater,
            # not a copy/rename into the addons directory.
            require(result("Settings.SetSettingValue", setting="general.addonupdates", value=0), "enable test repo updates")
            xbmc.executebuiltin("UpdateAddonRepos")
            wait_for(lambda: (details(TURBO) or {}).get("version") == second,
                     "repository automatic upgrade failed", 90)
            require(result("Settings.SetSettingValue", setting="general.addonupdates", value=2), "disable test repo updates")
        require((details(TURBO) or {}).get("version") == (second if phase == "upgrade" else first),
                "unexpected installed version")
        require(enabled(TURBO) and not enabled(STOCK) and not enabled(LEGACY), "provider conflict")
        native = xbmcaddon.Addon(TURBO)
        require(native.getSettingBool("rarturbo_enabled") and
                native.getSettingBool("rarturbo_preindex_enabled") and
                native.getSettingBool("rarturbo_preindex_full_library") and
                not native.getSettingBool("rarturbo_shared"), "settings not preserved")
        wait_for(lambda: READY in log() and PASS in log(), "active worker did not run")
        require("RAR Turbo preindex: pass failed" not in log(), "worker reported failure")
        report.update(archive_read(True))
        if phase == "upgrade":
            install(LEGACY, "0.2.3")
            require(not xbmcaddon.Addon(LEGACY).getSettingBool("enabled"),
                    "legacy default should be off")
    elif phase == "legacy":
        require(enabled(TURBO) and enabled(LEGACY) and not enabled(STOCK), "legacy conflict missing")
        wait_for(lambda: READY in log() and "legacy service enabled; integrated worker on standby" in log(),
                 "legacy guard did not initialize")
        require(PASS not in log(), "worker already ran despite legacy conflict")
        no_pass()
        require(PASS not in log(), "work during legacy conflict")
        set_enabled(LEGACY, False)
        wait_for(lambda: PASS in log(), "worker did not resume after legacy disabled")
        report.update(archive_read(True))
    elif phase == "stock-stage":
        require(enabled(TURBO) and not enabled(STOCK) and not enabled(LEGACY), "expected single provider")
        wait_for(lambda: READY in log() and PASS in log(), "worker not active before stock conflict")
        report.update(archive_read(True))
        if details(STOCK):
            set_enabled(STOCK, True)
            report["stock_conflict_staged"] = True
        elif config.get("stock_version"):
            install(STOCK, config["stock_version"])
            report["stock_conflict_staged"] = True
    elif phase == "stock-conflict":
        require(enabled(TURBO) and enabled(STOCK) and not enabled(LEGACY), "stock conflict missing")
        wait_for(lambda: READY in log(), "worker not initialized")
        require(PASS not in log(), "worker ran with two RAR providers")
        no_pass()
        require(PASS not in log(), "work during stock conflict")
        # Never try rar:// during ambiguity. Restore one provider then restart.
        set_enabled(TURBO, False)
        wait_for(lambda: STOP in log(), "hybrid service not stopped")
    elif phase == "stock-only":
        require(not enabled(TURBO) and enabled(STOCK), "stock rollback state")
        require(READY not in log(), "disabled hybrid started")
        report.update(archive_read(False))
        require(READY not in log(), "disabled hybrid started during stock read")
    else:
        raise RuntimeError("unknown fixture phase")


def main():
    marker = BASE / "fixture.json"
    if not marker.is_file():
        return
    config = json.loads(marker.read_text(encoding="utf-8"))
    if config.get("schema") != "rarturbo-install-ci-v1":
        return
    report = {"phase": config["phase"], "ok": False}
    try:
        run(config, report)
        report["ok"] = True
    except Exception as exc:
        report["error"] = str(exc)
    finally:
        tmp = BASE / "result.tmp"
        tmp.write_text(json.dumps(report), encoding="utf-8")
        os.replace(tmp, BASE / "result.json")
        xbmc.executebuiltin("Quit")


if __name__ == "__main__":
    main()
