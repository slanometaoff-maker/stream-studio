"""Проверки нарезок без окна: python tests/clips_test.py (нужны Pillow, numpy и ffmpeg)."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clips" / "program"))
from clipper import chat, freelayout, render

PLAN = NS(cam_rect=None, cam_on=True, game_on=True, cam_pos="top", fallback_full=False)
BASE = {"mode": "split", "cam": [0, 0, .25, .25], "game": [.2, 0, .6, 1]}


class Clips(unittest.TestCase):
    def test_old_layout_unchanged(self):
        blocks, seam, single = render.compute_blocks(PLAN, BASE, (1920, 1080))
        self.assertEqual([b["kind"] for b in blocks], ["cam", "game"])
        self.assertTrue(seam and not single)

    def test_free_layout_renders(self):
        for name, t in freelayout.TEMPLATES.items():
            blocks, seam, _ = render.compute_blocks(PLAN, {**BASE, **t}, (1920, 1080))
            for b in blocks:
                x, y, w, h = b["dst"]
                self.assertTrue(x >= 0 and y >= 0 and x + w <= 1080 and y + h <= 1920, name)
            self.assertAlmostEqual(render.default_sub_y(seam, blocks), t["sub_y"] * 1920, delta=1)
        if shutil.which("ffmpeg"):
            out = os.path.join(tempfile.mkdtemp(), "a.png")
            graph = render.base_graph(blocks, "blur", None)
            graph = graph if isinstance(graph, str) else graph[0]
            r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=1920x1080:d=1",
                                "-filter_complex", graph, "-map", "[base]", "-frames:v", "1", out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_fix_keeps_inside(self):
        self.assertEqual(freelayout.fix([.9, -1, 5, .01]), [0, 0, 1, .1])

    def test_chat_peaks(self):
        d = Path(tempfile.mkdtemp())
        lines = [f"{1000 + i * 20} 0" for i in range(30)] + ["1300 1"] * 20
        (d / "chat-activity.log").write_text("\n".join(lines))
        (d / "v.mp4.start").write_text("1000")
        os.environ["NAREZKI_DATA"] = str(d)
        found = chat.add_candidates([{"t": 10, "src": "peak"}], d / "v.mp4", 600, 3, lambda s: None)
        self.assertEqual([c["t"] for c in found], [10, 295])
        self.assertEqual(chat.add_candidates([], d / "other.mp4", 600, 3, lambda s: None), [])


if __name__ == "__main__":
    unittest.main()
