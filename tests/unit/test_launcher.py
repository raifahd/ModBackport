import subprocess
import sys
import unittest
from unittest.mock import patch

from processor.launcher import exchange


class LauncherTests(unittest.TestCase):
    def test_bounded_pipe_exchange(self):
        with subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        ) as process:
            data = bytes(220_000)
            self.assertEqual(exchange(process, data), data)

    def test_output_limit(self):
        with subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes(200))"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        ) as process:
            with patch("processor.launcher.OUTPUT", 100), self.assertRaisesRegex(ValueError, "output_limit"):
                exchange(process, b"")
