from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import demo
from thewholebit import qrgen


@unittest.skipUnless(qrgen.png_available(), "qrcode and Pillow are required")
class DemoSampleTests(unittest.TestCase):
    def test_sample_folder_is_created(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "samples"
            with contextlib.redirect_stdout(io.StringIO()):
                made = demo._make_samples(folder)

            self.assertEqual(made, len(demo.SAMPLES))
            for sample in demo.SAMPLES:
                self.assertTrue((folder / sample["name"]).is_file(), sample["name"])
            self.assertTrue((folder / "README.txt").is_file())
            classic = (folder / "00-classic.png").read_bytes()
            self.assertTrue(classic.startswith(b"\x89PNG"))

    def test_pick_port_returns_a_usable_port(self):
        port = demo._pick_port("127.0.0.1", 0)
        self.assertGreater(port, 0)


if __name__ == "__main__":
    unittest.main()
