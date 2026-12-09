from io import BytesIO
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from processor.launcher import exchange, handle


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

    def test_socket_separates_source_requests_from_jar_requests(self):
        for marker, source in ((b"", False), (b"S", True)):
            with self.subTest(source=source):
                connection = Mock()
                connection.makefile.return_value = BytesIO(marker + b"PKfixture")
                with patch("processor.launcher.run_parser", return_value=b'{"answer":true}') as parse:
                    handle(connection)
                    parse.assert_called_once_with(b"PKfixture", source=source)
                    connection.sendall.assert_called_once_with(b'{"answer":true}')
