"""Run the default Gitea and PostgreSQL images on a local Docker socket only."""
import argparse
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import time

STACK = Path(__file__).resolve().parents[1] / "stacks/gitea-postgres"

STARTUP_TIMEOUT = 120

SSH_TIMEOUT = 10
CLEANUP_TIMEOUT = 20


def run_phase(command, env, label, timeout, cancelled, capture=False):
    """Bound the Docker client and its Compose plugin, not just daemon-side work."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, env=env, start_new_session=True, text=True,
                          stdout=subprocess.PIPE if capture else None) as process:
        try:
            while True:
                if cancelled():
                    raise RuntimeError(f"smoke test cancelled by {cancelled()}")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError(f"{label} exceeded {timeout} seconds")
                try:
                    output, _ = process.communicate(timeout=min(.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
            return output
        finally:
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", type=Path, default=Path("/var/run/docker.sock"),
                        help="local Unix socket (default: /var/run/docker.sock)")
    socket = parser.parse_args().socket.resolve()
    if not socket.is_socket():
        parser.error("provide a local Docker Unix socket with --socket")

    # Do not inherit Compose overrides, image tags, credentials or remote endpoints.
    project = "forge-smoke-" + secrets.token_hex(8)
    env = dict(PATH=os.environ["PATH"], HOME=str(Path.home()),
               GITEA_URL="smoke.invalid", DATABASE_PASSWORD=secrets.token_hex(32),
               DATABASE_ADMIN_PASSWORD=secrets.token_hex(32))
    compose = ["docker", "--host", f"unix://{socket}", "compose", "--env-file", "/dev/null",
               "-p", project, "-f", str(STACK / "docker-compose.yml"),
               "-f", str(STACK / "compose.smoke.yml")]

    # Record cancellation instead of raising from a signal handler during Popen.
    # A repeated signal must not interrupt the already bounded cleanup.
    received = None

    def cancel(signum, frame):
        nonlocal received
        received = signal.Signals(signum).name

    previous = {sig: signal.signal(sig, cancel) for sig in (signal.SIGTERM, signal.SIGINT)}
    operation_error = None
    try:
        try:
            run_phase([*compose, "up", "-d", "--pull", "never", "--wait",
                       "--wait-timeout", str(STARTUP_TIMEOUT)], env, "Compose startup",
                      STARTUP_TIMEOUT, lambda: received)
            banner = run_phase([*compose, "exec", "-T", "db", "sh", "-c",
                                "timeout 5 nc gitea 22 | head -n 1"], env, "SSH probe",
                               SSH_TIMEOUT, lambda: received, capture=True)
            if not banner.startswith("SSH-2.0-"):
                raise RuntimeError("no SSH protocol banner on gitea:22")
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            operation_error = error
        finally:
            try:
                run_phase([*compose, "down", "--volumes", "--timeout", "4"], env,
                          f"cleanup of {project}", CLEANUP_TIMEOUT, lambda: None)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                first = operation_error or received
                prefix = f"{first}; " if first else ""
                raise RuntimeError(f"{prefix}cleanup unconfirmed for {project}: {error}") from error
        if operation_error:
            raise operation_error
        if received:
            raise RuntimeError(f"smoke test cancelled by {received}")
        print("Both services are healthy; Git SSH responded on private TCP port 22.")
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, RuntimeError) as error:
        sys.exit(str(error))
