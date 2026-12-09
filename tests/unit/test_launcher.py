from io import BytesIO
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

from processor.launcher import exchange, handle, run_parser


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
        for marker, mode in ((b"", "jar"), (b"S", "source"), (b"C", "compile"), (b"B", "build")):
            with self.subTest(mode=mode):
                connection = Mock()
                connection.makefile.return_value = BytesIO(marker + b"PKfixture")
                with patch("processor.launcher.run_parser", return_value=b'{"answer":true}') as parse:
                    handle(connection)
                    parse.assert_called_once_with(b"PKfixture", mode=mode)
                    connection.sendall.assert_called_once_with(b'{"answer":true}')

    def test_compile_launcher_is_opt_in_and_uses_fixed_isolation(self):
        with patch("processor.launcher.COMPILE_ENABLED", False):
            with self.assertRaisesRegex(RuntimeError, "parser_unavailable"):
                run_parser(b"example", mode="compile")
        process = Mock()
        process.wait.return_value = 0
        process.poll.return_value = 0
        manager = MagicMock()
        manager.__enter__.return_value = process
        with (
            patch("processor.launcher.COMPILE_ENABLED", True),
            patch("processor.launcher.subprocess.Popen", return_value=manager) as popen,
            patch("processor.launcher.subprocess.run") as cleanup,
            patch("processor.launcher.exchange", return_value=b"{}"),
        ):
            self.assertEqual(run_parser(b"PKfixture", mode="compile"), b"{}")
        command = popen.call_args.args[0]
        self.assertEqual(command[-1], "modbackport-source-compiler:local")
        self.assertIn("--network=none", command)
        self.assertIn("--read-only", command)
        self.assertIn("--cap-drop=ALL", command)
        self.assertNotIn("--volume", command)
        self.assertEqual(cleanup.call_args.args[0][:3], ["docker", "rm", "-f"])

    def test_candidate_uses_bounded_temporary_storage_and_disposable_image(self):
        with patch("processor.launcher.BUILD_ENABLED", False):
            with self.assertRaisesRegex(RuntimeError, "parser_unavailable"):
                run_parser(b"PKfixture", mode="build")
        process = Mock()
        process.wait.return_value = 0
        process.poll.return_value = 0
        manager = MagicMock()
        manager.__enter__.return_value = process
        with (
            patch("processor.launcher.BUILD_ENABLED", True),
            patch("processor.launcher.subprocess.Popen", return_value=manager) as popen,
            patch("processor.launcher.subprocess.run"),
            patch("processor.launcher.exchange", return_value=b"JPKfixture") as exchange,
        ):
            self.assertEqual(run_parser(b"PKfixture", mode="build"), b"JPKfixture")
        command = popen.call_args.args[0]
        self.assertEqual(command[-1], "modbackport-candidate-builder:local")
        for flag in ("--network=none", "--pull=never", "--rm", "--read-only", "--cap-drop=ALL", "--user=10002:10002"):
            self.assertIn(flag, command)
        self.assertTrue(any(flag.startswith("--tmpfs=/tmp:") and "noexec" in flag for flag in command))
        self.assertFalse(any(flag.startswith(("--mount", "--volume", "--env")) for flag in command))
        self.assertEqual(exchange.call_args.kwargs, {"timeout": 50, "limit": 16 * 1024 * 1024 + 1})
