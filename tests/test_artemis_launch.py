"""Launcher and PHP proxy checks using temporary files and local servers."""

from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LauncherTests(unittest.TestCase):
    def run_launcher(self, port):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            shutil.copy(ROOT / "run_flask.sh", fixture / "run_flask.sh")
            (fixture / ".env").touch()
            (fixture / ".venv/bin").mkdir(parents=True)
            (fixture / "bin").mkdir()
            flask = fixture / ".venv/bin/flask"
            flask.write_text("#!/bin/sh\nexit 1\n")
            flask.chmod(0o755)
            commands = {
                "tmux": '''#!/bin/sh
case "$1" in
  has-session) exit 1 ;;
  new-session) touch "$LAUNCH_TEST_STARTED" ;;
  *) exit 1 ;;
esac
''',
                "curl": "#!/bin/sh\nexit 0\n",
                "sleep": "#!/bin/sh\nexit 0\n",
            }
            for name, source in commands.items():
                script = fixture / "bin" / name
                script.write_text(source)
                script.chmod(0o755)
            started = fixture / "started"
            environment = dict(os.environ, FLASK_PORT=str(port),
                               PATH=str(fixture / "bin") + os.pathsep + os.environ["PATH"],
                               LAUNCH_TEST_STARTED=str(started))
            result = subprocess.run(["bash", str(fixture / "run_flask.sh")],
                                    env=environment, capture_output=True, text=True, timeout=10)
            return result, started.exists()

    def test_occupied_port_is_refused_before_launch(self):
        with socket.socket() as other_server:
            other_server.bind(("127.0.0.1", 0))
            other_server.listen()
            result, started = self.run_launcher(other_server.getsockname()[1])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(started)
        self.assertIn("unavailable", result.stdout)

    def test_dead_session_cannot_pass_another_servers_health_response(self):
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        result, started = self.run_launcher(port)
        self.assertTrue(started)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Flask didn't start.", result.stdout)
        self.assertNotIn("Flask is running", result.stdout)


class ProxyBackend(BaseHTTPRequestHandler):
    def do_GET(self):
        self.do_HEAD()
        self.wfile.write(b"proxy check")

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "11")
        self.end_headers()

    def log_message(self, *args):
        pass


class PhpProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # REVIEW_TEST_PHP can point to a PHP wrapper that loads the cURL extension.
        php = os.getenv("REVIEW_TEST_PHP") or shutil.which("php")
        if not php:
            raise unittest.SkipTest("PHP CLI with cURL is required for proxy tests.")
        check = subprocess.run([php, "-r", "exit(extension_loaded('curl') ? 0 : 1);"],
                               capture_output=True, timeout=10)
        if check.returncode:
            raise unittest.SkipTest("PHP CLI with cURL is required for proxy tests.")
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        fixture = Path(directory.name)
        backend = HTTPServer(("127.0.0.1", 0), ProxyBackend)
        cls.addClassCleanup(backend.server_close)
        cls.addClassCleanup(backend.shutdown)
        threading.Thread(target=backend.serve_forever, daemon=True).start()
        shutil.copy(ROOT / "php/app.php", fixture / "app.php")
        (fixture / "config.php").write_text(
            f"<?php define('FLASK_PORT', {backend.server_port});\n"
        )
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            cls.port = reservation.getsockname()[1]
        log = tempfile.TemporaryFile(mode="w+")
        cls.addClassCleanup(log.close)
        frontend = subprocess.Popen([php, "-S", f"127.0.0.1:{cls.port}", "-t", str(fixture)],
                                    stdout=log, stderr=log)

        def stop_frontend():
            frontend.terminate()
            frontend.wait(timeout=5)

        cls.addClassCleanup(stop_frontend)
        for _ in range(100):
            if frontend.poll() is not None:
                log.seek(0)
                raise RuntimeError(log.read())
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=.1):
                    return
            except OSError:
                time.sleep(.05)
        raise RuntimeError("PHP test server did not start.")

    def test_get_and_head_reach_a_healthy_backend(self):
        # /login now redirects to login.php, so check an API route instead
        for path in ("/api/me", "/static/style.css"):
            for method in ("GET", "HEAD"):
                with self.subTest(method=method, path=path):
                    connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
                    self.addCleanup(connection.close)
                    connection.request(method, "/app.php" + path)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), b"proxy check" if method == "GET" else b"")


if __name__ == "__main__":
    unittest.main()
