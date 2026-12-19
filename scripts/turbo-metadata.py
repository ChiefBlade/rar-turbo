# SPDX-License-Identifier: GPL-2.0-or-later
"""Change display metadata only: preserve the Kodi add-on ID, ABI and dependencies."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

def update(data):
    root = ET.fromstring(data)
    if root.get("id") not in ("vfs.rar", "vfs.rar.turbo"):
        raise ValueError("Unexpected addon id")
    root.set("name", "RAR Turbo")
    root.set("provider-name", "spiff / ChiefBlade")
    metadata = root.find("extension[@point='xbmc.addon.metadata']")
    if metadata is None:
        raise ValueError("Missing metadata")
    texts = {
        "en_GB": ("Faster RAR browsing, playback and seeking", "RAR Turbo accelerates supported uncompressed multi-part RAR archives using reusable indexes. Local indexes work independently; optionally read published shared indexes over SMB. Full volume checks remain in place. Unsupported archives use Kodi's original RAR handling, including temporary extraction when required.[CR][CR]Original RAR add-on: spiff and Kodi contributors. Turbo development: ChiefBlade / RAR Turbo contributors. Independent project based on Kodi's vfs.rar."),
        "sv_SE": ("Snabbare mappöppning, uppspelning och spolning i RAR", "RAR Turbo effektiviserar kompatibla okomprimerade RAR-arkiv med flera delar genom återanvändbara index. Lokala index fungerar självständigt; delade index via SMB är valfria. Alla volymkontroller finns kvar. Arkiv som inte stöds av Turbo hanteras av Kodis ursprungliga RAR-funktion, med tillfällig uppackning vid behov.[CR][CR]Original: spiff och Kodis bidragsgivare. Turbo-utveckling: ChiefBlade / RAR Turbo-projektets bidragsgivare. Fristående projekt baserat på Kodis vfs.rar."),
    }
    for lang, (summary, desc) in texts.items():
        for tag, value in (("summary", summary), ("description", desc)):
            node = metadata.find(f"{tag}[@lang='{lang}']")
            if node is None:
                node = ET.SubElement(metadata, tag, {"lang":lang})
            node.text = value
    source = metadata.find("source")
    if source is not None:
        source.text = "https://github.com/ChiefBlade/rar-turbo"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)

if __name__ == "__main__":
    path = Path(sys.argv[1])
    path.write_bytes(update(path.read_bytes()))
