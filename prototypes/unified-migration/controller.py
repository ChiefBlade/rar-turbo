# SPDX-License-Identifier: GPL-2.0-or-later
"""Migration controller: synthetic disposable Kodi profile only."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_controller as b

NATIVE = "22.0.5.6000"
HYBRID = "22.0.5.6001"
ROLLBACK = "22.0.5.6003"
LEGACY_STOP = "CServiceAddonManager: stopping " + b.LEGACY


def version():
    return (b.details(b.TURBO) or {}).get("version")


def upgrade(wanted):
    b.require(b.result("Settings.SetSettingValue", setting="general.addonupdates", value=0),
              "enable update")
    b.xbmc.executebuiltin("UpdateAddonRepos")
    b.wait_for(lambda: version() == wanted, "repository upgrade failed", 90)
    b.require(b.result("Settings.SetSettingValue", setting="general.addonupdates", value=2),
              "disable update")



def unpin_rollback():
    # Only the disposable test profile may have its update rules changed.
    b.require((b.BASE.parents[2] / ".rarturbo-disposable-ci").is_file(),
              "not a disposable Kodi profile")
    # Kodi RC2's AddonInfo Auto update toggle clears PIN_OLD_VERSION (and
    # all other rules). The offline runner requires exactly the pin first.
    b.require(b.result("Settings.SetSettingValue", setting="general.addonupdates", value=0),
              "enable update before unpin")
    x = b.xbmc
    x.executebuiltin('ActivateWindow(addonbrowser,"addons://user/all",return)')
    b.wait_for(lambda: x.getCondVisibility("Window.IsActive(10040)"),
               "addon browser not active")
    x.executebuiltin("SetFocus(50)")
    selected = lambda: x.getInfoLabel("Container.ListItem.Property(Addon.ID)")
    # Search by exact addon ID, not a localized label or fixed item position.
    for _ in range(40):
        if selected() == b.TURBO:
            break
        x.executebuiltin("Action(Down)")
        b.require(not b.MONITOR.waitForAbort(0.25), "Kodi aborted during addon selection")
    b.require(selected() == b.TURBO, "could not select exact Turbo addon")
    x.executebuiltin("Action(Info)")
    b.wait_for(lambda: x.getCondVisibility("Window.IsActive(10146)"),
               "addon information not active")
    b.wait_for(lambda: x.getCondVisibility("Control.IsEnabled(13)"),
               "auto-update toggle unavailable")
    x.executebuiltin("SendClick(10146,13)")
    b.require(not b.MONITOR.waitForAbort(0.5), "Kodi aborted during unpin")
    if x.getCondVisibility("Window.IsActive(10146)"):
        x.executebuiltin("Action(Back)")
    upgrade(ROLLBACK)


def check_legacy(addon):
    for k, v in (("enabled", True), ("full_library", True), ("skip_existing", False),
                 ("show_progress", False), ("skip_deferred", False), ("test_total", True),
                 ("publish_shared", False)):
        b.require(addon.getSettingBool(k) == v, "legacy settings changed: " + k)
    b.require(addon.getSettingInt("test_limit") == 20 and addon.getSettingInt("idle_delay") == 0,
              "legacy integers changed")


def run(config, report):
    phase = config["phase"]
    b.require(b.enabled(b.REPO) and not b.enabled("repository.xbmc.org"), "repository isolation")
    if phase == "migration-install":
        b.require(b.details(b.TURBO) is None and b.details(b.LEGACY) is None, "profile not fresh")
        if b.enabled(b.STOCK):
            b.set_enabled(b.STOCK, False)
        b.xbmc.executebuiltin("UpdateAddonRepos")
        b.install(b.TURBO, NATIVE)
        n = b.xbmcaddon.Addon(b.TURBO)
        b.setting(n, "rarturbo_enabled", True)
        b.setting(n, "rarturbo_shared", False)
        b.install(b.LEGACY, "0.2.3")
        l = b.xbmcaddon.Addon(b.LEGACY)
        for k, v in (("full_library", True), ("skip_existing", False), ("show_progress", False),
                     ("skip_deferred", False), ("test_total", True), ("publish_shared", False)):
            b.setting(l, k, v)
        b.require(l.setSettingInt("test_limit", 20) and l.setSettingInt("idle_delay", 0), "legacy integers")
        b.setting(l, "enabled", True)
    elif phase == "migration-baseline":
        b.require(version() == NATIVE and b.enabled(b.LEGACY) and b.enabled(b.TURBO)
                  and not b.enabled(b.STOCK), "baseline state")
        check_legacy(b.xbmcaddon.Addon(b.LEGACY))
        b.wait_for(lambda: b.PASS in b.log(), "legacy worker did not run")
        b.require(b.READY not in b.log(), "native-only unexpectedly has hybrid service")
        report.update(b.archive_read(True))
        # Explicit runtime quiescence. Offline migration never alters add-on DB.
        b.set_enabled(b.LEGACY, False)
        b.wait_for(lambda: LEGACY_STOP in b.log(), "legacy service did not stop")
    elif phase == "migration-hybrid":
        b.require(version() == NATIVE and not b.enabled(b.LEGACY), "legacy not quiesced")
        upgrade(HYBRID)
        b.wait_for(lambda: b.READY in b.log(), "hybrid service not started")
        b.require(b.enabled(b.TURBO) and not b.enabled(b.LEGACY) and not b.enabled(b.STOCK),
                  "provider or worker conflict")
        n = b.xbmcaddon.Addon(b.TURBO)
        for k, v in (("enabled", False), ("full_library", False), ("publish_shared", False),
                     ("skip_existing", False), ("show_progress", False), ("skip_deferred", False),
                     ("test_total", True)):
            b.require(n.getSettingBool("rarturbo_preindex_" + k) == v, "migrated value: " + k)
        b.require(n.getSettingInt("rarturbo_preindex_test_limit") == 20 and
                  n.getSettingInt("rarturbo_preindex_idle_delay") == 0, "migrated integers")
        b.require(n.getSettingBool("rarturbo_enabled") and not n.getSettingBool("rarturbo_shared"),
                  "native settings changed")
        b.require(b.PASS not in b.log(), "unexpected worker activity")
        b.no_pass(12)
        report.update(b.archive_read(True))
    elif phase == "migration-rollback":
        b.require(version() == HYBRID and not b.enabled(b.LEGACY), "rollback precondition")
        unpin_rollback()
        manifest = b.BASE.parent.parent / "addons" / b.TURBO / "addon.xml"
        b.require(not ET.parse(manifest).getroot().findall("extension[@point='xbmc.service']"),
                  "restored package still has worker")
        b.require(not (manifest.parent / "rarturbo_preindex_entry.py").exists(),
                  "restored package retains hybrid script")
        # Reactivate old worker only AFTER the hybrid has been removed.
        b.wait_for(lambda: b.STOP in b.log(), "hybrid service did not stop")
        b.set_enabled(b.LEGACY, True)
        check_legacy(b.xbmcaddon.Addon(b.LEGACY))
    elif phase == "migration-final":
        b.require(version() == ROLLBACK and b.enabled(b.TURBO) and b.enabled(b.LEGACY)
                  and not b.enabled(b.STOCK), "restored state")
        b.require(b.READY not in b.log(), "hybrid still active")
        b.wait_for(lambda: b.PASS in b.log(), "restored legacy did not run")
        check_legacy(b.xbmcaddon.Addon(b.LEGACY))
        report.update(b.archive_read(True))
    else:
        raise RuntimeError("unexpected migration phase")


b.run = run
if __name__ == "__main__":
    b.main()
