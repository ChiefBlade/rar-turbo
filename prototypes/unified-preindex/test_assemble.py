# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import xml.etree.ElementTree as ET

from assemble import assemble, merge_manifest, merge_settings, MODULES, PREFIX
from rarturbo_preindex_entry import Settings, LEGACY

SOURCE = Path(__file__).resolve().parents[2] / "service.rarturbo.preindex"

def native_xml(provider="vfs.rar.turbo"):
    return f'<addon id="{provider}" version="22.0.5" name="RAR Turbo"><requires><import addon="kodi.binary.instance.vfs" version="4.0.0"/></requires><extension point="kodi.vfs" library_windx="a.dll" library_android="a.so" library_ios="a.dylib"/><extension point="xbmc.addon.metadata"><platform>all</platform></extension></addon>'

def native_settings(provider="vfs.rar.turbo"):
    return f'<settings version="1"><section id="{provider}"><category id="general" label="30010"><group id="1"><setting id="rarturbo_enabled" type="boolean" label="30027"><default>false</default><control type="toggle"/></setting></group></category></section></settings>'

class AssemblyTests(unittest.TestCase):
    def test_both_ids(self):
        for provider in ("vfs.rar", "vfs.rar.turbo"):
            original = ET.fromstring(native_xml(provider))
            result = merge_manifest(native_xml(provider), (SOURCE / "addon.xml").read_bytes())
            self.assertEqual(original.attrib, result.attrib)
            self.assertEqual(original.find("extension").attrib, result.find("extension").attrib)
            self.assertEqual(original.find("requires/import").attrib, result.find("requires/import").attrib)
            self.assertEqual(result.findall("extension")[1].get("point"), "xbmc.service")
            self.assertEqual(result.findall("requires/import")[1].get("addon"), "xbmc.python")
            merged = merge_settings(native_settings(provider), (SOURCE / "resources/settings.xml").read_bytes(), provider)
            fields = {e.get("id"):e for e in merged.iter("setting")}
            self.assertEqual(fields["rarturbo_enabled"].findtext("default"), "false")
            self.assertEqual(fields[PREFIX+"enabled"].findtext("default"), "false")
            self.assertEqual(fields[PREFIX+"publish_shared"].findtext("default"), "false")
            self.assertEqual(fields[PREFIX+"full_library"].findtext("default"), "false")
            self.assertEqual(fields[PREFIX+"test_limit"].findtext("default"), "5")
            self.assertEqual(len(fields), 12)

    def test_staged_copy_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            native = root / "native"
            (native / "resources/language/resource.language.en_gb").mkdir(parents=True)
            catalog = native / "resources/language/resource.language.en_gb/strings.po"
            catalog.write_text('msgctxt "#30027"\nmsgid "Turbo"\nmsgstr ""\n', encoding="utf-8")
            (native / "addon.xml").write_text(native_xml())
            (native / "resources/settings.xml").write_text(native_settings())
            binary = native / "a.dll"
            binary.write_bytes(b"synthetic immutable binary")
            output = root / "output"
            assemble(native, SOURCE, output)
            self.assertEqual((output / "a.dll").read_bytes(), binary.read_bytes())
            self.assertEqual((native / "addon.xml").read_text(), native_xml())
            for name in MODULES:
                self.assertEqual((output / "rarturbo_preindex" / name).read_bytes(), (SOURCE / name).read_bytes())
            self.assertIn('msgctxt "#31000"', (output / catalog.relative_to(native)).read_text())
            self.assertNotIn('msgctxt "#31000"', catalog.read_text())
            with self.assertRaises(ValueError):
                assemble(native, SOURCE, output)

    def test_reject_collision(self):
        with self.assertRaises(ValueError):
            merge_settings(native_settings().replace('id="general"', f'id="{PREFIX}general"'),
                           (SOURCE / "resources/settings.xml").read_bytes(), "vfs.rar.turbo")

class SettingsTests(unittest.TestCase):
    def make(self, provider="vfs.rar.turbo"):
        self.values = {PREFIX+"enabled":True, "rarturbo_enabled":True}
        self.active = set()
        self.native = Mock()
        self.native.getAddonInfo.side_effect = lambda key: provider if key == "id" else "profile"
        self.native.getSettingBool.side_effect = self.values.get
        self.native.getSettingInt.return_value = 5
        self.native.getSettingString.return_value = "test"
        self.native.setSettingBool.side_effect = lambda key, value: self.values.__setitem__(key, value) or True
        self.visibility = Mock(side_effect=lambda cond: cond[22:-1] in self.active)
        return Settings(self.native, self.visibility)

    def test_gate_and_setting_mapping(self):
        for provider, other in (("vfs.rar", "vfs.rar.turbo"), ("vfs.rar.turbo", "vfs.rar")):
            s = self.make(provider)
            self.assertTrue(s.getSettingBool("enabled"))
            self.active.add(LEGACY)
            self.assertFalse(s.getSettingBool("enabled"))
            self.active.clear()
            self.active.add(other)
            self.assertFalse(s.getSettingBool("enabled"))
            self.active.clear()
            self.values["rarturbo_enabled"] = False
            self.assertFalse(s.getSettingBool("enabled"))
            self.values["rarturbo_enabled"] = True
            self.assertTrue(s.setSettingBool("enabled", False))
            self.visibility.reset_mock()
            self.assertFalse(s.getSettingBool("enabled"))
            self.visibility.assert_not_called()
            self.assertTrue(self.values["rarturbo_enabled"])
            self.assertEqual(s.getSettingInt("test_limit"), 5)
            self.native.getSettingInt.assert_called_once_with(PREFIX+"test_limit")
            self.assertEqual(s.getSettingString("publish_folder"), "test")
            self.native.getSettingString.assert_called_once_with(PREFIX+"publish_folder")
            self.assertEqual(s.getAddonInfo("profile"), "profile")

    def test_uncertain_visibility_fails_closed(self):
        s = self.make()
        self.visibility.side_effect = RuntimeError("unavailable")
        self.assertFalse(s.getSettingBool("enabled"))

if __name__ == "__main__":
    unittest.main()
