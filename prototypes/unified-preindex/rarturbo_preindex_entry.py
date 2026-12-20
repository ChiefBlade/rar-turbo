# SPDX-License-Identifier: GPL-2.0-or-later
"""Entry point for the experimental, optional Python worker in the native addon."""
import os
import sys

PREFIX = "rarturbo_preindex_"
LEGACY = "service.rarturbo.preindex"
PROVIDERS = {"vfs.rar", "vfs.rar.turbo"}


class Settings:
    """Only the worker's keys are namespaced; the native profile is unchanged."""

    def __init__(self, native, visibility):
        self.native = native
        self.visibility = visibility
        self.provider = native.getAddonInfo("id")

    def getSettingBool(self, key):
        if key == "enabled":
            # Never start a second worker or use an ambiguous rar:// provider.
            # Fail closed if settings or Kodi visibility are unavailable.
            try:
                if not self.native.getSettingBool(PREFIX + key):
                    return False
                if self.provider not in PROVIDERS:
                    return False
                if self.visibility(f"System.AddonIsEnabled({LEGACY})"):
                    return False
                other = next(iter(PROVIDERS - {self.provider}))
                if self.visibility(f"System.AddonIsEnabled({other})"):
                    return False
                return bool(self.native.getSettingBool("rarturbo_enabled"))
            except Exception:
                return False
        return self.native.getSettingBool(PREFIX + key)

    def getSettingInt(self, key):
        return self.native.getSettingInt(PREFIX + key)

    def getSettingString(self, key):
        return self.native.getSettingString(PREFIX + key)

    def setSettingBool(self, key, value):
        return self.native.setSettingBool(PREFIX + key, value)

    def getAddonInfo(self, key):
        return self.native.getAddonInfo(key)


def main():
    import xbmc
    import xbmcaddon
    native = xbmcaddon.Addon()
    if native.getAddonInfo("id") not in PROVIDERS:
        return
    # The original worker and cache/publication modules remain unmodified.
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "rarturbo_preindex"))
    import service
    service.addon = Settings(native, xbmc.getCondVisibility)
    try:
        if xbmc.getCondVisibility(f"System.AddonIsEnabled({LEGACY})"):
            xbmc.log("RAR Turbo integrated preindex: legacy service enabled; integrated worker on standby", xbmc.LOGINFO)
    except Exception:
        pass  # The worker gate fails closed if visibility cannot be queried.
    xbmc.log("RAR Turbo integrated preindex: service ready", xbmc.LOGINFO)
    service.main()


if __name__ == "__main__":
    main()
