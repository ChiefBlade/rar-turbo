# SPDX-License-Identifier: GPL-2.0-or-later
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service.rarturbo.preindex"))
from indexer import archive_root, library_roots, prewarm

ROOT = "rar://smb%3a%2f%2fserver%2fvideo%2fa.part01.rar/"
OTHER = "rar://smb%3a%2f%2fserver%2fvideo%2fb.rar/"

def rpc(request):
    r = json.loads(request)
    key = {"VideoLibrary.GetMovies":"movies", "VideoLibrary.GetEpisodes":"episodes",
           "VideoLibrary.GetMusicVideos":"musicvideos"}[r["method"]]
    items = {"movies": [ROOT+"one.mkv", ROOT+"two.mkv", "smb://server/normal.mkv"],
             "episodes": [ROOT+"three.mkv", OTHER+"episode.mkv"],
             "musicvideos": []}[key]
    start = r["params"]["limits"]["start"]
    page = items[start:start+1]
    return json.dumps({"result": {key: [{"file": x} for x in page],
                 "limits":{"start":start,"end":start+len(page),"total":len(items)}}})

class PreindexTests(unittest.TestCase):
    def test_root_preserves_encoding(self):
        self.assertEqual(archive_root(ROOT+"nested/name.mkv"), ROOT)
        self.assertEqual(archive_root("rar://%2ftmp%2fmovie.RAR/video.mkv"),
                         "rar://%2ftmp%2fmovie.RAR/")
        for value in (None, "", "smb://a/m.rar", "stack://"+ROOT+"a.mkv",
                      ROOT, "rar://file.zip/video", ROOT+"a.mkv|option"):
            self.assertIsNone(archive_root(value))

    def test_paged_dedupe_all_libraries(self):
        self.assertEqual(list(library_roots(rpc, lambda: True)), [ROOT, OTHER])

    def test_serial_and_error(self):
        called = []
        def listing(root):
            called.append(root)
            if root == OTHER:
                raise OSError("private")
            return [], ["movie.mkv"]
        result = prewarm(rpc, listing, lambda: True, lambda: True)
        self.assertEqual(called, [ROOT, OTHER])
        self.assertEqual(result, {"attempted":2,"listed":1,"empty_or_failed":1})

    def test_cancel_between_archives(self):
        called = []
        result = prewarm(rpc, lambda root: (called.append(root) or ([], ["x"])),
                         lambda: True, lambda: False)
        self.assertEqual(called, [ROOT])
        self.assertEqual(result["attempted"], 1)

    def test_probe_limit(self):
        called = []
        result = prewarm(rpc, lambda root: (called.append(root) or ([], ["x"])),
                         lambda: True, lambda: True, max_archives=1)
        self.assertEqual(called, [ROOT])
        self.assertEqual(result["attempted"], 1)

    def test_disabled_no_rpc(self):
        result = prewarm(lambda _: self.fail("unexpected RPC"),
                         lambda _: self.fail("unexpected list"), lambda: False, lambda: False)
        self.assertEqual(result["attempted"], 0)

    def test_rpc_error(self):
        with self.assertRaises(RuntimeError):
            list(library_roots(lambda _: '{"error":{}}', lambda: True))

    def test_stalled_pagination(self):
        with self.assertRaises(RuntimeError):
            list(library_roots(lambda _: '{"result":{"movies":[],"limits":{"end":0,"total":1}}}',
                               lambda: True))


# Mock Kodi service APIs for the one-shot completion behaviour.
class ServiceTests(unittest.TestCase):
    def setUp(self):
        import importlib.util
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        self.settings = {"enabled": True, "full_library": False}
        def set_value(key, value):
            self.settings[key] = value
            return True
        self.addon = SimpleNamespace(getSettingBool=self.settings.get, setSettingBool=Mock(side_effect=set_value))
        self.monitor = SimpleNamespace(abortRequested=Mock(return_value=False), waitForAbort=Mock(return_value=False))
        self.player = SimpleNamespace(isPlaying=Mock(return_value=False))
        self.dialog = SimpleNamespace(ok=Mock())
        xbmc = SimpleNamespace(Monitor=lambda: self.monitor, Player=lambda: self.player,
                               getCondVisibility=Mock(return_value=False), log=Mock(), LOGINFO=1,
                               LOGWARNING=2, executeJSONRPC=rpc)
        mods = {"xbmc": xbmc, "xbmcaddon": SimpleNamespace(Addon=lambda: self.addon),
                "xbmcgui": SimpleNamespace(Dialog=lambda: self.dialog),
                "xbmcvfs": SimpleNamespace(listdir=Mock(return_value=([], ["x"])))}
        with patch.dict(sys.modules, mods):
            spec = importlib.util.spec_from_file_location("test_service", Path(__file__).resolve().parents[1] / "service.rarturbo.preindex/service.py")
            self.service = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.service)

    def test_completion_disables_and_reports_real_counts(self):
        self.service.test_finished({"attempted":5,"listed":4,"empty_or_failed":1})
        self.assertFalse(self.settings["enabled"])
        msg = self.dialog.ok.call_args[0][1]
        self.assertIn("5/5", msg)
        self.assertIn("Listed: 4", msg)
        self.assertIn("failed: 1", msg)

    def test_fewer_archives_reports_actual_count(self):
        self.service.run_pass(True)
        self.assertFalse(self.settings["enabled"])
        self.assertIn("2/5", self.dialog.ok.call_args[0][1])

    def test_full_library_does_not_auto_disable(self):
        self.service.run_pass(False)
        self.assertTrue(self.settings["enabled"])
        self.dialog.ok.assert_not_called()

    def test_cancel_no_false_completion(self):
        self.settings["enabled"] = False
        self.service.test_finished({"attempted":1,"listed":1,"empty_or_failed":0})
        self.dialog.ok.assert_not_called()

    def test_query_failure_stops_and_reports(self):
        self.service.test_finished(None)
        self.assertFalse(self.settings["enabled"])
        self.assertIn("failed", self.dialog.ok.call_args[0][1])

    def test_shutdown_no_dialog(self):
        self.monitor.abortRequested.return_value = True
        self.service.test_finished({"attempted":5,"listed":5,"empty_or_failed":0})
        self.dialog.ok.assert_not_called()

    def test_reset_failure_blocks_until_stop(self):
        self.addon.setSettingBool.side_effect = lambda *_: False
        self.monitor.waitForAbort.return_value = True
        self.service.test_finished({"attempted":5,"listed":5,"empty_or_failed":0})
        self.assertIn("reset failed", self.dialog.ok.call_args[0][1])
        self.monitor.waitForAbort.assert_called_once_with(5)

if __name__ == "__main__":
    unittest.main()
