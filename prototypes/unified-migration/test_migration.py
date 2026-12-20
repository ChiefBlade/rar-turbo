# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path
import tempfile
import unittest
from argparse import Namespace
import xml.etree.ElementTree as ET

import migration as m
import prepare_upgrade as u


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.native, self.legacy = self.root / "native", self.root / "legacy"
        self.native.mkdir()
        self.legacy.mkdir()
        self.n = self.native / "settings.xml"
        self.l = self.legacy / "settings.xml"
        self.n.write_bytes(b'<settings version="2"><setting id="rarturbo_enabled">true</setting><setting id="native_other" default="true">7</setting></settings>')
        self.l.write_bytes(b'<settings version="2"><setting id="enabled">true</setting><setting id="full_library">true</setting><setting id="publish_shared">true</setting><setting id="test_limit">20</setting><setting id="publish_folder">test path</setting></settings>')
        (self.legacy / "retry-turbo-v1.json").write_text('{"schema":1,"namespace":"old","entries":{}}')
        self.backup = self.root / "backup"

    def prepare(self):
        return m.plan(self.native, self.legacy, "old", "new")

    def test_roundtrip(self):
        old, legacy = self.n.read_bytes(), self.l.read_bytes()
        retry = (self.legacy / "retry-turbo-v1.json").read_bytes()
        approved = self.prepare()
        m.apply(self.native, self.legacy, self.backup, approved)
        root, entries = m.parse(self.n.read_bytes())
        for key in m.DISARM:
            self.assertEqual(entries[m.PREFIX + key].text, "false")
        self.assertEqual(entries[m.PREFIX + "test_limit"].text, "20")
        self.assertEqual(entries[m.PREFIX + "publish_folder"].text, "test path")
        self.assertEqual((self.backup / "native-settings-original.xml").read_bytes(), old)
        self.assertFalse((self.native / "retry-turbo-v1.json").exists())
        self.assertEqual(self.l.read_bytes(), legacy)
        self.assertEqual((self.legacy / "retry-turbo-v1.json").read_bytes(), retry)
        # Native edits after migration must survive rollback.
        entries["native_other"].text = "9"
        self.n.write_bytes(ET.tostring(root))
        m.rollback(self.native, self.backup)
        _, values = m.parse(self.n.read_bytes())
        self.assertEqual(set(values), {"rarturbo_enabled", "native_other"})
        self.assertEqual(values["native_other"].text, "9")
        self.assertEqual(self.l.read_bytes(), legacy)

    def test_kodi22_profile_version4(self):
        for p in (self.n, self.l):
            p.write_bytes(p.read_bytes().replace(b'version="2"', b'version="4"'))
        m.apply(self.native, self.legacy, self.backup, self.prepare())
        self.assertEqual(m.parse(self.n.read_bytes())[0].get("version"), "4")
        m.rollback(self.native, self.backup)
        self.assertEqual(m.parse(self.n.read_bytes())[0].get("version"), "4")

    def test_stale_plan_conflict(self):
        approved = self.prepare()
        self.l.write_bytes(self.l.read_bytes().replace(b"20", b"25"))
        with self.assertRaises(ValueError):
            m.apply(self.native, self.legacy, self.backup, approved)
        self.assertFalse(self.backup.exists())

    def test_existing_worker_or_retry(self):
        self.n.write_bytes(self.n.read_bytes().replace(b"</settings>", b'<setting id="rarturbo_preindex_enabled">false</setting></settings>'))
        with self.assertRaises(ValueError):
            self.prepare()
        self.n.write_bytes(b'<settings version="2"><setting id="rarturbo_enabled">true</setting></settings>')
        (self.native / "retry-turbo-v1.json").touch()
        with self.assertRaises(ValueError):
            self.prepare()

    def test_invalid_source(self):
        for bad in (b"21", b"-5", b"105"):
            self.l.write_bytes(b'<settings version="2"><setting id="test_limit">' + bad + b'</setting></settings>')
            with self.assertRaises(ValueError):
                self.prepare()
        self.l.write_bytes(b'<settings version="2"><setting id="enabled">true</setting><setting id="enabled">false</setting></settings>')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_changed_migrated_setting_blocks_rollback(self):
        m.apply(self.native, self.legacy, self.backup, self.prepare())
        self.n.write_bytes(self.n.read_bytes().replace(b'rarturbo_preindex_test_limit">20', b'rarturbo_preindex_test_limit">25'))
        changed = self.n.read_bytes()
        with self.assertRaises(ValueError):
            m.rollback(self.native, self.backup)
        self.assertEqual(self.n.read_bytes(), changed)


class PrepareUpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.args = Namespace(userdata=root / "userdata", native_id="vfs.rar", offline_copy=True,
                              backup=root / "backup", source_version="22.0.5.8",
                              target_version="22.0.5.11", preview=False)
        data = self.args.userdata / "addon_data"
        native, legacy = data / self.args.native_id, data / u.LEGACY
        native.mkdir(parents=True)
        legacy.mkdir()
        self.n, self.l = native / "settings.xml", legacy / "settings.xml"
        self.n.write_bytes(b'<settings version="4"><setting id="rarturbo_enabled">true</setting></settings>')
        self.l.write_bytes(b'<settings version="4"><setting id="enabled">true</setting></settings>')
        self.r = legacy / "retry-turbo-v1.json"
        self.r.write_bytes(b'{"schema":1,"namespace":"old","entries":{}}')

    def test_preview_cancel_and_confirm(self):
        old = self.n.read_bytes()
        self.args.preview = True
        self.assertFalse(u.prepare(self.args, lambda _: self.fail("preview prompted"), lambda _: None))
        self.args.preview = False
        self.assertFalse(u.prepare(self.args, lambda _: "no", lambda _: None))
        self.assertEqual(self.n.read_bytes(), old)
        self.assertFalse(self.args.backup.exists())
        self.assertTrue(u.prepare(self.args, lambda _: "MIGRERA", lambda _: None))
        self.assertEqual((self.args.backup / "native-settings-original.xml").read_bytes(), old)
        self.assertEqual((self.args.backup / "legacy-settings-original.xml").read_bytes(), self.l.read_bytes())
        self.assertEqual((self.args.backup / "legacy-retry-original.json").read_bytes(), self.r.read_bytes())
        values = m.parse(self.n.read_bytes())[1]
        for k in m.DISARM:
            self.assertEqual(values[m.PREFIX+k].text, "false")
        self.assertTrue(self.r.exists())

    def test_source_changes_after_prompt(self):
        old = self.n.read_bytes()
        def change(_):
            self.l.write_bytes(self.l.read_bytes().replace(b"true", b"false"))
            return "MIGRERA"
        with self.assertRaises(ValueError):
            u.prepare(self.args, change, lambda _: None)
        self.assertFalse(self.args.backup.exists())
        self.assertEqual(self.n.read_bytes(), old)

    def test_reject_backup_inside_profile(self):
        self.args.backup = self.args.userdata / "backup"
        with self.assertRaises(ValueError):
            u.prepare(self.args, lambda _: self.fail("unsafe path prompted"), lambda _: None)
        self.assertFalse(self.args.backup.exists())


if __name__ == "__main__":
    unittest.main()
