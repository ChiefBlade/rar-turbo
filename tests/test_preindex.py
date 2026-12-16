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

if __name__ == "__main__":
    unittest.main()
