# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from prepare import FLAG, IDS, PROBE_SCRIPT, manifest, settings, prepare, enable_test_addons

def original(provider, library, name):
    return f'''<addon id="{provider}" version="22.0.5" name="RAR">
      <requires><import addon="kodi.binary.instance.vfs" minversion="3.0.1" version="3.0.1"/></requires>
      <extension point="kodi.vfs" protocols="rar" files="true" {library}="{name}"/>
      <extension point="xbmc.addon.metadata"><platform>test</platform><license>GPL-2.0-or-later</license></extension>
    </addon>'''.encode()

class ManifestTests(unittest.TestCase):
    def test_platforms_and_both_ids(self):
        for provider in IDS:
            for library, name in [
                ("library_windows", "vfs.rar.dll"),
                ("library_android", "libvfs.rar.so"),
                ("library_darwin_embedded", "vfs.rar.22.0.5.dylib"),
                ("library_linux", "vfs.rar.so.22.0.5"),
                ("library_osx", "vfs.rar.dylib"),
            ]:
                with self.subTest(provider=provider, library=library):
                    source = original(provider, library, name)
                    old, new = ET.fromstring(source), manifest(source)
                    self.assertEqual(old.attrib, new.attrib)
                    self.assertEqual(old.find("extension").attrib, new.find("extension").attrib)
                    self.assertEqual([e.get("point") for e in new.findall("extension")],
                                     ["kodi.vfs", "xbmc.service", "xbmc.addon.metadata"])
                    self.assertEqual(new.findall("extension")[1].get("library"), PROBE_SCRIPT)
                    self.assertEqual(new.find("requires")[0].attrib, old.find("requires")[0].attrib)
                    self.assertEqual(new.find("requires")[1].attrib, {"addon":"xbmc.python","version":"3.0.0"})
                    self.assertEqual(ET.tostring(new.findall("extension")[-1]), ET.tostring(old.findall("extension")[-1]))
    def test_refuse_duplicate_service(self):
        with self.assertRaises(ValueError):
            manifest(ET.tostring(manifest(original("vfs.rar", "library_windows", "vfs.rar.dll"))))
    def test_refuse_unknown_id(self):
        with self.assertRaises(ValueError):
            manifest(original("vfs.other", "library_windows", "other.dll"))
    def test_refuse_non_vfs_main(self):
        root = ET.fromstring(original("vfs.rar", "library_windows", "vfs.rar.dll"))
        ext = root.find("extension")
        root.remove(ext)
        root.append(ext)
        with self.assertRaises(ValueError):
            manifest(ET.tostring(root))
    def test_settings_preserve_original(self):
        for provider in IDS:
            src = f'<settings version="1"><section id="{provider}"><category id="general"><group id="1"><setting id="rarturbo_enabled" type="boolean"><default>false</default></setting></group></category></section></settings>'
            old = ET.fromstring(src)
            new = settings(src, provider)
            self.assertEqual(ET.tostring(old.find("section/category")), ET.tostring(new.find("section/category")))
            self.assertEqual(new.find(f".//setting[@id='{FLAG}']/default").text, "false")
            with self.assertRaises(ValueError):
                settings(ET.tostring(new), provider)
            with self.assertRaises(ValueError):
                settings(src, "wrong")
    def test_refuse_real_installation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaisesRegex(ValueError, "disposable"):
                prepare(root, "hybrid")
            self.assertEqual(list(root.iterdir()), [])
    def test_only_disposable_system_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "system").mkdir()
            (root / "system/addon-manifest.xml").write_text('<addons><addon>xbmc.python</addon><addon optional="true">vfs.rar</addon></addons>')
            enable_test_addons(root, ["vfs.rar.turbo"])
            entries = ET.parse(root / "system/addon-manifest.xml").getroot().findall("addon")
            self.assertEqual([a.text for a in entries], ["xbmc.python", "vfs.rar.turbo"])
            self.assertEqual(entries[1].get("optional"), "true")

if __name__ == "__main__":
    unittest.main()
