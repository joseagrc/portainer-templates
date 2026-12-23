"""Exercise the local smoke CLI without starting containers or a Docker daemon."""
import fcntl
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

RUNNER = Path(__file__).with_name("smoke_gitea_postgres.py")
PLUGIN = """
import fcntl, os, time
with open("child.lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    open("child.ready", "w").close()
    time.sleep(30)
"""
FAKE_DOCKER = """
import pathlib, subprocess, sys
phase = next(x for x in ("up", "exec", "down") if x in sys.argv)
project = sys.argv[sys.argv.index("-p") + 1]
with open("calls", "a") as calls:
    print(phase, project, file=calls)
if phase in pathlib.Path("stall").read_text().split():
    subprocess.run([sys.executable, "-c", PLUGIN], check=True)
elif phase == "exec":
    print("SSH-2.0-test")
"""


class SmokeLifecycle(unittest.TestCase):
    def exercise(self, stall, cancel=False):
        with tempfile.TemporaryDirectory() as temp, socket.socket(socket.AF_UNIX) as sock:
            root = Path(temp)
            sock.bind(str(root / "sock"))
            cli = root / "docker"
            cli.write_text(f"#!{sys.executable}\nPLUGIN = {PLUGIN!r}\n" + FAKE_DOCKER)
            cli.chmod(0o700)
            (root / "stall").write_text(stall)
            driver = ("import runpy,sys; m=runpy.run_path(sys.argv.pop(1)); "
                      "main=m['main']; main.__globals__.update("
                      "STARTUP_TIMEOUT=2, SSH_TIMEOUT=2, CLEANUP_TIMEOUT=2); main()")
            proc = subprocess.Popen(
                [sys.executable, "-c", driver, str(RUNNER), "--socket", str(root / "sock")],
                cwd=root, env=dict(os.environ, PATH=temp + os.pathsep + os.environ["PATH"]),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 6
                while not (root / "child.ready").exists():
                    self.assertIsNone(proc.poll(), "runner exited before the plugin started")
                    self.assertLess(time.monotonic(), deadline, "plugin never reported ready")
                    time.sleep(.02)
                # The ready marker is created by the plugin after it takes this lock.
                with (root / "child.lock").open() as lock:
                    if cancel:
                        proc.send_signal(signal.SIGTERM)
                    _, err = proc.communicate(timeout=8)
                    self.assertNotEqual(proc.returncode, 0)
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                calls = [line.split() for line in (root / "calls").read_text().splitlines()]
                self.assertEqual(len({project for _, project in calls}), 1)
                self.assertEqual([phase for phase, _ in calls],
                                 ["up", "down"] if "up" in stall else ["up", "exec", "down"])
                return err
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()

    def test_startup_deadline_stops_ready_plugin(self):
        self.assertIn("startup exceeded", self.exercise("up"))

    def test_sigterm_stops_ready_plugin_and_cleans_project(self):
        self.assertIn("SIGTERM", self.exercise("up", cancel=True))

    def test_ssh_deadline_still_cleans_project(self):
        self.assertIn("SSH probe exceeded", self.exercise("exec"))

    def test_cleanup_deadline_identifies_project(self):
        self.assertRegex(self.exercise("down"), r"cleanup.*forge-smoke-.*exceeded")


if __name__ == "__main__":
    unittest.main()
