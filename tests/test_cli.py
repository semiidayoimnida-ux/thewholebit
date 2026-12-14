from __future__ import annotations

import io
import sys
import unittest
from unittest import mock

from thewholebit import cli


class _AsciiStream(io.StringIO):
    encoding = "ascii"

    def write(self, text: str) -> int:
        text.encode("ascii")
        return super().write(text)


class TerminalQrTests(unittest.TestCase):
    def test_falls_back_to_ascii_blocks(self):
        stream = _AsciiStream()
        with mock.patch.object(sys, "stdout", stream):
            cli._print_qr_art("██  ██")
        self.assertEqual(stream.getvalue(), "##  ##\n")


if __name__ == "__main__":
    unittest.main()
