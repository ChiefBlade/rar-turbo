# SPDX-License-Identifier: GPL-2.0-or-later
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service.rarturbo.preindex"))
from indexer import archive_root, library_roots, prewarm
from cacheprobe import CacheProbe, cache_name, classify, record_digest
import tempfile
import struct
import zlib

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
                               getCondVisibility=Mock(side_effect=lambda cond: cond.startswith("System.AddonIsEnabled")), getGlobalIdleTime=Mock(return_value=1000), log=Mock(), LOGINFO=1,
                               LOGWARNING=2, executeJSONRPC=rpc)
        def resolve(key=None):
            if key == "vfs.rar.turbo":
                raise RuntimeError("disabled")
            return self.addon
        mods = {"xbmc": xbmc, "xbmcaddon": SimpleNamespace(Addon=resolve),
                "xbmcgui": SimpleNamespace(Dialog=lambda: self.dialog),
                "xbmcvfs": SimpleNamespace(listdir=Mock(return_value=([], ["x"])))}
        with patch.dict(sys.modules, mods):
            spec = importlib.util.spec_from_file_location("test_service", Path(__file__).resolve().parents[1] / "service.rarturbo.preindex/service.py")
            self.service = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.service)

    def test_skip_missing_provider_lookup(self):
        from unittest.mock import Mock
        native = Mock()
        native.getSettingBool.return_value = True
        self.service.xbmcaddon.Addon = Mock(return_value=native)
        self.service.xbmc.getCondVisibility.side_effect = lambda cond: "vfs.rar.turbo" in cond
        self.assertEqual(self.service.provider()[0], "vfs.rar.turbo")
        self.service.xbmcaddon.Addon.assert_called_once_with("vfs.rar.turbo")

    def test_stream_and_optional_total(self):
        for total in (False, True):
            self.settings.update(enabled=True, test_total=total)
            events = []
            def query(req):
                events.append("query")
                r = json.loads(req)
                if r["method"] != "VideoLibrary.GetMovies":
                    return json.dumps({"result":{"limits":{"end":0,"total":0}}})
                start = r["params"]["limits"]["start"]
                return json.dumps({"result":{"movies":[{"file":ROOT.replace("a.part",str(start)+".part")+"a"}],
                    "limits":{"end":start+1,"total":9}}})
            self.service.xbmc.executeJSONRPC = query
            self.service.xbmcvfs.listdir.side_effect = lambda root: (events.append("list") or ([],["film"]))
            self.service.run_pass(True)
            self.assertEqual(events[:2], ["query","list"])
            self.assertEqual(events.count("list"), 5)
            self.assertEqual(events.count("query"), 11 if total else 5)
            self.assertEqual("/9." in self.dialog.ok.call_args[0][1], total)

    def test_conflict_blocks_pass(self):
        from unittest.mock import Mock
        self.service.xbmcaddon.Addon = Mock(return_value=self.addon)
        self.service.run_pass(True)
        self.service.xbmcvfs.listdir.assert_not_called()
        self.assertIn("exactly one", self.dialog.ok.call_args[0][1])

    def test_no_provider(self):
        from unittest.mock import Mock
        self.service.xbmcaddon.Addon = Mock(side_effect=RuntimeError())
        with self.assertRaises(ValueError):
            self.service.provider()

    def test_named_provider_profile(self):
        from unittest.mock import Mock
        native = Mock()
        native.getAddonInfo.return_value = "/private/turbo"
        native.getSettingBool.return_value = True
        self.service.xbmcaddon.Addon = Mock(side_effect=[RuntimeError(), native])
        self.service.xbmcvfs.translatePath = lambda path: path
        key, active = self.service.provider()
        self.assertEqual(key, "vfs.rar.turbo")
        self.assertEqual(self.service.cache_probe(active).path, "/private/turbo/rarturbo-index")

    def test_turbo_off(self):
        from unittest.mock import Mock
        native = Mock()
        native.getSettingBool.return_value = False
        self.service.xbmcaddon.Addon = Mock(side_effect=[RuntimeError(), native])
        with self.assertRaisesRegex(ValueError, "Enable RAR Turbo"):
            self.service.provider()

    def test_completion_disables_and_reports_real_counts(self):
        self.service.test_finished({"attempted":5,"listed":4,"empty_or_failed":1,"created":2,"updated":1,"existing":1,"no_matching_record":0,"unconfirmed":1,"seconds":12.3,"skipped_existing":3})
        self.assertFalse(self.settings["enabled"])
        msg = self.dialog.ok.call_args[0][1]
        self.assertIn("5/5", msg)
        self.assertIn("Listed: 4", msg)
        self.assertIn("failed: 1", msg)
        self.assertIn("skipped (not revalidated): 3", msg)

    def test_fewer_archives_reports_actual_count(self):
        self.service.run_pass(True)
        self.assertFalse(self.settings["enabled"])
        self.assertIn("2/5", self.dialog.ok.call_args[0][1])

    def test_limit_is_bounded_and_reported(self):
        from unittest.mock import patch, Mock
        self.addon.getSettingInt = Mock(return_value=25)
        self.assertEqual(self.service.test_limit(),25)
        stats = {"attempted":2,"listed":2,"empty_or_failed":0,"created":2,"updated":0,
                 "existing":0,"no_matching_record":0,"unconfirmed":0,"skipped_existing":5}
        with patch.object(self.service, "prewarm", return_value=dict(stats)) as mocked:
            self.service.run_pass(True)
            self.assertEqual(mocked.call_args.kwargs["max_archives"],25)
        self.assertIn("2/25",self.dialog.ok.call_args[0][1])
        for bad in (0,101,-5,7,True,"25"):
            self.addon.getSettingInt.return_value=bad
            self.assertEqual(self.service.test_limit(),5)

    def test_progress_lifecycle_and_playback(self):
        from unittest.mock import Mock
        progress_dialog = Mock()
        self.service.xbmcgui.DialogProgressBG = Mock(return_value=progress_dialog)
        progress = self.service.TestProgress(10)
        progress.update("starting", {"attempted":2,"skipped_existing":5,"created":2})
        self.assertEqual(progress_dialog.update.call_args.args,
                         (20,"RAR Turbo Preindex","Archive 3/10 | Skipped 5 | New 2"))
        self.player.isPlaying.return_value=True
        progress.update("completed", {"attempted":3})
        progress_dialog.close.assert_called_once()
        self.assertIsNone(progress.dialog)
        self.player.isPlaying.return_value=False
        progress.update("completed", {"attempted":3})
        self.assertEqual(progress_dialog.update.call_args.args[0],30)
        progress.close()
        self.assertEqual(progress_dialog.close.call_count,2)

    def test_progress_failure_does_not_break_pass(self):
        from unittest.mock import Mock
        self.settings["show_progress"]=True
        self.service.xbmcgui.DialogProgressBG=Mock(side_effect=RuntimeError("GUI unavailable"))
        self.service.run_pass(True)
        self.assertFalse(self.settings["enabled"])
        self.assertIn("2/5",self.dialog.ok.call_args[0][1])

    def test_progress_closed_on_rpc_error(self):
        from unittest.mock import Mock, patch
        self.settings["show_progress"]=True
        progress_dialog=Mock()
        self.service.xbmcgui.DialogProgressBG=Mock(return_value=progress_dialog)
        with patch.object(self.service,"prewarm",side_effect=RuntimeError("bad")):
            self.service.run_pass(True)
        progress_dialog.close.assert_called_once()
        self.assertIn("failed",self.dialog.ok.call_args.args[1])

    def test_service_skip_only_in_limited_mode(self):
        from unittest.mock import patch
        self.settings["skip_existing"] = True
        stats = {"attempted":0,"listed":0,"empty_or_failed":0,"created":0,"updated":0,
                 "existing":0,"no_matching_record":0,"unconfirmed":0,"skipped_existing":5}
        with patch.object(self.service, "prewarm", return_value=dict(stats)) as mocked:
            self.service.run_pass(True)
            self.assertTrue(mocked.call_args.kwargs["skip_existing"])
            self.assertEqual(mocked.call_args.kwargs["max_archives"],5)
        self.settings["enabled"] = True
        with patch.object(self.service, "prewarm", return_value=dict(stats)) as mocked:
            self.service.run_pass(False)
            self.assertFalse(mocked.call_args.kwargs["skip_existing"])
            self.assertIsNone(mocked.call_args.kwargs["max_archives"])

    def test_full_library_does_not_auto_disable(self):
        self.service.run_pass(False)
        self.assertTrue(self.settings["enabled"])
        self.dialog.ok.assert_not_called()

    def test_cancel_no_false_completion(self):
        self.settings["enabled"] = False
        self.service.test_finished({"attempted":1,"listed":1,"empty_or_failed":0,"created":0,"updated":0,"existing":1,"no_matching_record":0,"unconfirmed":0,"seconds":1.0,"skipped_existing":0})
        self.dialog.ok.assert_not_called()

    def test_query_failure_stops_and_reports(self):
        self.service.test_finished(None)
        self.assertFalse(self.settings["enabled"])
        self.assertIn("failed", self.dialog.ok.call_args[0][1])

    def test_shutdown_no_dialog(self):
        self.monitor.abortRequested.return_value = True
        self.service.test_finished({"attempted":5,"listed":5,"empty_or_failed":0,"created":0,"updated":0,"existing":5,"no_matching_record":0,"unconfirmed":0,"seconds":2.0,"skipped_existing":0})
        self.dialog.ok.assert_not_called()

    def test_reset_failure_blocks_until_stop(self):
        self.addon.setSettingBool.side_effect = lambda *_: False
        self.monitor.waitForAbort.return_value = True
        self.service.test_finished({"attempted":5,"listed":5,"empty_or_failed":0,"created":0,"updated":0,"existing":5,"no_matching_record":0,"unconfirmed":0,"seconds":2.0,"skipped_existing":0})
        self.assertIn("reset failed", self.dialog.ok.call_args[0][1])
        self.monitor.waitForAbort.assert_called_once_with(5)

class ProbeTests(unittest.TestCase):
    @staticmethod
    def record(name, extra=b"data"):
        name = name.encode()
        payload = b"RTI1" + struct.pack("<Q", len(name)) + name + extra
        return payload + struct.pack("<Q", zlib.crc32(payload))

    def test_hash_known_vector(self):
        self.assertEqual(cache_name("rar://a/")[0], "12638187200555641996.rti")

    def test_record_crc_and_name(self):
        data = self.record("a.part01.rar")
        self.assertIsNotNone(record_digest(data, "a.part01.rar"))
        self.assertIsNone(record_digest(data, "other.rar"))
        self.assertIsNone(record_digest(data[:-1]+b"x", "a.part01.rar"))
        self.assertIsNone(record_digest(b"RTI1", "a.part01.rar"))

    def test_observe_created_existing_updated(self):
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            name, archive = cache_name(ROOT)
            target = Path(path) / name
            before = probe.snapshot(ROOT)
            target.write_bytes(self.record(archive))
            after = probe.snapshot(ROOT)
            self.assertEqual(classify(before, after), "created")
            self.assertEqual(classify(after, probe.snapshot(ROOT)), "existing")
            target.write_bytes(self.record(archive, b"different"))
            self.assertEqual(classify(after, probe.snapshot(ROOT)), "updated")
            target.unlink()
            self.assertEqual(classify(after, probe.snapshot(ROOT)), "no_matching_record")

    def test_unknown_not_hit(self):
        probe = CacheProbe(None)
        self.assertEqual(classify(probe.snapshot(ROOT), probe.snapshot(ROOT)), "unconfirmed")

    def test_integration_counters(self):
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            def listing(root):
                name, archive = cache_name(root)
                (Path(path) / name).write_bytes(self.record(archive))
                return [], ["x"]
            first = prewarm(rpc, listing, lambda: True, lambda: True, probe=probe)
            second = prewarm(rpc, listing, lambda: True, lambda: True, probe=probe)
            self.assertEqual(first["created"], 2)
            self.assertEqual(second["existing"], 2)
            self.assertEqual(second["created"], 0)

class SkipTests(unittest.TestCase):
    def make_rpc(self, roots):
        def query(request):
            r = json.loads(request)
            key = {"VideoLibrary.GetMovies":"movies", "VideoLibrary.GetEpisodes":"episodes",
                   "VideoLibrary.GetMusicVideos":"musicvideos"}[r["method"]]
            items = roots if key == "movies" else []
            start = r["params"]["limits"]["start"]
            page = items[start:start+3]
            return json.dumps({"result": {key:[{"file": x+"video.mkv"} for x in page],
                              "limits":{"start":start,"end":start+len(page),"total":len(items)}}})
        return query

    def test_skip_and_progress_across_batches(self):
        roots = [f"rar://smb%3a%2f%2fserver%2fmedia%2f{i}.rar/" for i in range(13)]
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            calls = []
            def put(root):
                name, archive = cache_name(root)
                (Path(path) / name).write_bytes(ProbeTests.record(archive))
            for root in roots[:5]:
                put(root)
            def listing(root):
                calls.append(root)
                put(root)
                return [], ["x"]
            rpc = self.make_rpc(roots)
            first = prewarm(rpc, listing, lambda: True, lambda: True,
                            max_archives=5, probe=probe, skip_existing=True)
            self.assertEqual(calls, roots[5:10])
            self.assertEqual((first["skipped_existing"],first["attempted"],first["created"]), (5,5,5))
            calls.clear()
            second = prewarm(rpc, listing, lambda: True, lambda: True,
                             max_archives=5, probe=probe, skip_existing=True)
            self.assertEqual(calls, roots[10:])
            self.assertEqual((second["skipped_existing"],second["attempted"],second["created"]), (10,3,3))
            calls.clear()
            third = prewarm(rpc, listing, lambda: True, lambda: True,
                            max_archives=5, probe=probe, skip_existing=True)
            self.assertEqual(calls, [])
            self.assertEqual((third["skipped_existing"],third["attempted"]), (13,0))

    def test_progress_order_and_counts(self):
        events=[]
        roots=[ROOT, OTHER]
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name,archive=cache_name(ROOT)
            (Path(path)/name).write_bytes(ProbeTests.record(archive))
            prewarm(self.make_rpc(roots),lambda _: ([],["x"]),
                    lambda:True,lambda:True,probe=probe,skip_existing=True,
                    progress=lambda phase,stats:events.append((phase,stats["attempted"],stats["skipped_existing"])))
        self.assertEqual(events,[("skipped",0,1),("starting",0,1),("completed",1,1)])

    def test_unknown_or_invalid_are_not_skipped(self):
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            name, _ = cache_name(ROOT)
            (Path(path) / name).write_bytes(b"bad")
            for candidate in (CacheProbe(None), probe):
                calls=[]
                stats = prewarm(self.make_rpc([ROOT]), lambda root: (calls.append(root) or ([],["x"])),
                                lambda: True, lambda: True, max_archives=5,
                                probe=candidate, skip_existing=True)
                self.assertEqual(calls,[ROOT])
                self.assertEqual(stats["skipped_existing"],0)

    def test_existing_can_be_retested(self):
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name, archive=cache_name(ROOT)
            (Path(path)/name).write_bytes(ProbeTests.record(archive))
            calls=[]
            stats=prewarm(self.make_rpc([ROOT]),lambda root:(calls.append(root) or ([],["x"])),
                          lambda:True,lambda:True,probe=probe,skip_existing=False)
            self.assertEqual(calls,[ROOT])
            self.assertEqual(stats["existing"],1)

    def test_skipped_items_do_not_delay(self):
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name,archive=cache_name(ROOT)
            (Path(path)/name).write_bytes(ProbeTests.record(archive))
            stats=prewarm(self.make_rpc([ROOT]),lambda _: self.fail("listed skipped root"),
                          lambda:True,lambda: self.fail("delayed skipped root"),
                          probe=probe,skip_existing=True)
            self.assertEqual(stats["skipped_existing"],1)

class RetryTests(unittest.TestCase):
    def test_persistence_expiry_privacy_and_version(self):
        from retry import RetryJournal
        import os
        with tempfile.TemporaryDirectory() as path:
            filename = os.path.join(path, "retry.json")
            now = [1000]
            root = "rar://smb%3a%2f%2fuser%3apassword%40server%2fa.rar/"
            j = RetryJournal(filename, "22.0.5.4", lambda: now[0])
            self.assertFalse(j.deferred(root))
            j.observe(root, "no_matching_record")
            self.assertTrue(j.deferred(root))
            self.assertNotIn("password", Path(filename).read_text())
            self.assertNotIn(root, Path(filename).read_text())
            self.assertTrue(RetryJournal(filename, "22.0.5.4", lambda: now[0]).deferred(root))
            self.assertFalse(RetryJournal(filename, "new", lambda: now[0]).deferred(root))
            now[0] += 86400
            self.assertFalse(j.deferred(root))
            self.assertFalse(RetryJournal(filename, "22.0.5.4", lambda: now[0]).deferred(root))

    def test_short_retry_and_success_clears(self):
        from retry import RetryJournal
        now = [1000]
        j = RetryJournal(None, "v", lambda: now[0])
        for kind in ("empty_or_failed", "unconfirmed"):
            j.observe(ROOT, kind)
            self.assertTrue(j.deferred(ROOT))
            now[0] += 900
            self.assertFalse(j.deferred(ROOT))
        j.observe(ROOT, "no_matching_record")
        j.observe(ROOT, "created")
        self.assertFalse(j.deferred(ROOT))

    def test_corrupt_and_unwritable_fail_open(self):
        from retry import RetryJournal
        with tempfile.TemporaryDirectory() as path:
            filename = Path(path) / "retry.json"
            for data in ("broken", "[]", '{"schema":1,"namespace":"v","entries":{"bad":1}}'):
                filename.write_text(data)
                self.assertFalse(RetryJournal(str(filename), "v").deferred(ROOT))
            j = RetryJournal(str(filename / "impossible"), "v")
            j.observe(ROOT, "no_matching_record")
            self.assertTrue(j.deferred(ROOT))

    def test_deferred_skips_do_not_consume_limit_or_delay(self):
        from retry import RetryJournal
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            j = RetryJournal(None, "v")
            j.observe(ROOT, "no_matching_record")
            calls = []
            result = prewarm(rpc, lambda root: (calls.append(root) or ([], ["x"])),
                             lambda: True, lambda: self.fail("unexpected delay"),
                             max_archives=1, probe=probe, skip_existing=True, retry=j)
            self.assertEqual(calls, [OTHER])
            self.assertEqual(result["skipped_deferred"], 1)
            self.assertEqual(result["attempted"], 1)
            self.assertTrue(j.deferred(OTHER))
            calls.clear()
            result = prewarm(rpc, lambda root: (calls.append(root) or ([], ["x"])),
                             lambda: True, lambda: True, max_archives=1,
                             probe=probe, retry=j, skip_deferred=False)
            self.assertEqual(calls, [ROOT])
            self.assertEqual(result["skipped_deferred"], 0)

    def test_existing_record_precedes_deferral(self):
        from retry import RetryJournal
        with tempfile.TemporaryDirectory() as path:
            probe = CacheProbe(path)
            name, archive = cache_name(ROOT)
            (Path(path) / name).write_bytes(ProbeTests.record(archive))
            j = RetryJournal(None, "v")
            j.observe(ROOT, "no_matching_record")
            calls = []
            result = prewarm(rpc, lambda root: (calls.append(root) or ([], ["x"])),
                             lambda: True, lambda: True, max_archives=1,
                             probe=probe, retry=j, skip_existing=False)
            self.assertEqual(calls, [ROOT])
            self.assertEqual(result["existing"], 1)
            self.assertFalse(j.deferred(ROOT))

    def test_failed_listing_cooldown(self):
        from retry import RetryJournal
        j = RetryJournal(None, "v")
        def failure(root):
            raise OSError("private")
        result = prewarm(rpc, failure, lambda: True, lambda: True,
                         max_archives=1, probe=CacheProbe(None), retry=j)
        self.assertEqual(result["empty_or_failed"], 1)
        self.assertTrue(j.deferred(ROOT))

class IncrementalTests(unittest.TestCase):
    @staticmethod
    def encoded(archive="a.part01.rar"):
        def string(s):
            b=s.encode()
            return struct.pack("<Q",len(b))+b
        payload=b"RTI1"+string(archive)+string("video.mkv")+struct.pack("<QQ",100,2)
        for n in (archive,"a.part02.rar"):
            payload+=string(n)+struct.pack("<QQQQ",10,50,100,1234)
        return payload+struct.pack("<Q",zlib.crc32(payload))

    def test_endpoints_and_bad_record(self):
        from incremental import endpoints
        data=self.encoded()
        self.assertEqual(endpoints(data,"a.part01.rar"),[("a.part01.rar",100,1234),("a.part02.rar",100,1234)])
        self.assertIsNone(endpoints(data[:-1]+b"x","a.part01.rar"))
        self.assertIsNone(endpoints(self.encoded("../danger.rar"),"../danger.rar"))

    def test_endpoint_stat_and_change(self):
        from incremental import endpoint_match
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name, _=cache_name(ROOT)
            (Path(path)/name).write_bytes(self.encoded())
            calls=[]
            def stat(path):
                calls.append(path)
                return SimpleNamespace(st_size=lambda:100,st_mtime=lambda:1234)
            self.assertTrue(endpoint_match(probe,ROOT,stat,lambda:True))
            self.assertEqual(len(calls),2)
            self.assertFalse(endpoint_match(probe,ROOT,lambda _:SimpleNamespace(st_size=lambda:101,st_mtime=lambda:1234),lambda:True))
            self.assertIsNone(endpoint_match(probe,ROOT,stat,lambda:False))

    def test_status_distinguishes_record_and_retry(self):
        from incremental import status
        from retry import RetryJournal
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name,_=cache_name(ROOT)
            (Path(path)/name).write_bytes(self.encoded())
            retry=RetryJournal(None,"v")
            retry.observe(OTHER,"no_matching_record")
            self.assertEqual(status([ROOT,OTHER],probe,retry,lambda:True),
                             dict(total=2,indexed=1,deferred=1,pending=0,unknown=0))

    def test_incremental_only_work_on_new_or_changed(self):
        with tempfile.TemporaryDirectory() as path:
            probe=CacheProbe(path)
            name,_=cache_name(ROOT)
            (Path(path)/name).write_bytes(self.encoded())
            calls=[]
            result=prewarm(rpc,lambda root:(calls.append(root) or ([],["x"])),
                           lambda:True,lambda:True,probe=probe,roots=[ROOT,OTHER],
                           unchanged=lambda root:True)
            self.assertEqual(calls,[OTHER])
            self.assertEqual(result["endpoint_unchanged"],1)
            calls.clear()
            result=prewarm(rpc,lambda root:(calls.append(root) or ([],["x"])),
                           lambda:True,lambda:True,probe=probe,roots=[ROOT],
                           unchanged=lambda root:False)
            self.assertEqual(calls,[ROOT])
            self.assertEqual(result["endpoint_changed_or_unknown"],1)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        from publisher import Publisher, filename
        from types import SimpleNamespace
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.probe = CacheProbe(temp.name)
        self.root = ROOT.replace("server", "user%3aexample%40server")
        self.local = self.folder / cache_name(self.root)[0]
        self.local.write_bytes(IncrementalTests.encoded())
        self.target = self.folder / filename(b"video/a.part01.rar")
        self.live = lambda _: SimpleNamespace(st_size=lambda:100, st_mtime=lambda:1234)
        self.publisher = Publisher(self.probe,"smb://server/",temp.name,self.live,lambda:True)

    def test_exact_key_no_credentials(self):
        from publisher import identity, filename, mapped_root
        self.assertEqual(filename(b"A/film.rar"),"rts1-9491737957441381700.rts")
        self.assertEqual(identity("D:/Films/A/film.rar",mapped_root("D:\\Films")),b"A/film.rar")
        self.assertEqual(self.publisher.publish(self.root),"published")
        self.assertEqual(self.target.read_bytes(),b"RTS1\nvideo/a.part01.rar\n"+self.local.read_bytes())
        self.assertEqual(self.publisher.publish(self.root),"identical")

    def test_wrong_mapping_and_traversal(self):
        from publisher import identity, mapped_root
        for path in ["smb://server2/movie.rar","smb://server/../movie.rar",
                     "smb://server/a%2fb.rar","smb://server/a.rar|token"]:
            with self.assertRaises(ValueError):
                identity(path,"smb://server/")
        with self.assertRaises(ValueError):
            mapped_root("smb://user@server/")

    def test_collision_and_lock(self):
        lock = Path(str(self.target)+".lock")
        lock.mkdir()
        self.publisher(self.root)
        self.assertTrue(lock.is_dir())
        lock.rmdir()
        self.target.write_bytes(b"RTS1\nother/a.part01.rar\n")
        self.publisher(self.root)
        self.assertEqual(self.publisher.counts["not_published"],2)
        self.assertEqual(self.target.read_bytes(),b"RTS1\nother/a.part01.rar\n")

    def test_bad_stale_aborted_and_failed_publish(self):
        from unittest.mock import patch
        self.target.write_bytes(b"RTS1\nvideo/a.part01.rar\nprevious")
        self.local.write_bytes(b"corrupt")
        self.publisher(self.root)
        self.local.write_bytes(IncrementalTests.encoded())
        from types import SimpleNamespace
        self.publisher.stat = lambda _: SimpleNamespace(st_size=lambda:101,st_mtime=lambda:1234)
        self.publisher(self.root)
        self.publisher.stat = self.live
        self.publisher.active = lambda:False
        self.publisher(self.root)
        self.publisher.active = lambda:True
        with patch("publisher.os.replace",side_effect=OSError()):
            self.publisher(self.root)
        self.assertEqual(self.publisher.counts["not_published"],4)
        self.assertEqual(self.target.read_bytes(),b"RTS1\nvideo/a.part01.rar\nprevious")
        self.assertEqual(set(self.folder.iterdir()),{self.local,self.target})

    def test_limited_and_full(self):
        def run(**kwargs):
            return prewarm(None,lambda _: ([],["movie"]),lambda:True,lambda:True,
                           probe=self.probe,roots=[self.root],**kwargs)
        run()
        self.assertFalse(self.target.exists())
        run(skip_existing=True,publish=self.publisher)
        self.assertFalse(self.target.exists())
        run(max_archives=1,publish=self.publisher)
        self.assertTrue(self.target.exists())
        self.target.unlink()
        stats=run(unchanged=lambda _:True,publish=self.publisher)
        self.assertEqual(stats["attempted"],0)
        self.assertTrue(self.target.exists())



class WindowsCacheIdentityTests(unittest.TestCase):
    def test_drive_path_matches_native_forward_slashes(self):
        from urllib.parse import quote
        from cacheprobe import archive_path
        def root(path):
            return "rar://" + quote(path, safe="") + "/"
        for slash, backslash in (("D:/video/test.rar", r"D:\video\test.rar"),
                                 ("c:/Films/åäö/test.rar", r"c:\Films\åäö\test.rar")):
            self.assertEqual(archive_path(root(backslash)), slash)
            self.assertEqual(cache_name(root(backslash)), cache_name(root(slash)))
            self.assertEqual(cache_name(root(backslash))[1], "test.rar")
        # No guesswork about any other protocol or path style.
        for value in (r"/tmp/a\b.rar", r"smb://server/video/a\b.rar",
                      r"nfs://server/video/a\b.rar", r"\\server\share\a.rar", r"D:relative\a.rar"):
            self.assertEqual(archive_path(root(value)), value)

if __name__ == "__main__":
    unittest.main()
