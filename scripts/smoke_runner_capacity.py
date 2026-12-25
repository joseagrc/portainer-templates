"""Exercise the runner bootstrap with the cached image; no daemon socket, network or registration."""
import json
import subprocess
import tempfile
from pathlib import Path

from test_gitea_runner import render


def main():
    with tempfile.TemporaryDirectory() as tmp:
        fixtures = Path(tmp)
        # Keep the image's run.sh; intercept only register and daemon. All config
        # commands use the real binary, including the bootstrap's capacity edit.
        probe = fixtures / "gitea-runner"
        probe.write_text("""#!/bin/sh
set -eu
real=/usr/local/bin/gitea-runner
case "$1" in
    register)
        [ "${PROBE_FIRST_REGISTRATION:-}" = 1 ] && [ "$2" = --config ] && [ "$3" = "$CONFIG_FILE" ] || exit 70
        capacity=$("$real" --config "$3" config get runner.capacity)
        state=$("$real" --config "$3" config runner-file)
        [ "$PWD" = /data ] && [ ! -e .runner ] && [ ! -e "$state" ] || exit 71
        printf 'offline registration fixture' > "$state"
        printf 'register:%s:%s/%s\\n' "$capacity" "$PWD" "$state" ;;
    daemon)
        if [ "${PROBE_FIRST_REGISTRATION:-}" = 1 ]; then
            state=$("$real" --config "$3" config runner-file)
            [ "$(cat "$state")" = "offline registration fixture" ] || exit 72
        fi
        [ "$#" -eq 3 ] && [ "$2" = --config ] && [ "$3" = "$CONFIG_FILE" ] || exit 65
        [ "$(umask)" = 0027 ] || { echo "Daemon inherited the wrong umask: $(umask)" >&2; exit 68; }
        [ "$(stat -c %a "$3")" = 600 ] || { echo "Runtime config is not private" >&2; exit 69; }
        "$real" --config "$3" config get runner.capacity
        exec "$real" --config "$3" config runner-file ;;
    --config|-c) [ "$3" = config ] || exit 66; exec "$real" "$@" ;;
    *) echo "Unexpected runner invocation" >&2; exit 67 ;;
esac
""")
        probe.chmod(0o755)
        state = fixtures / "data"
        state.mkdir()
        for name in (".runner", ".existing-runner"):
            (state / name).write_text("offline fixture")
        custom = fixtures / "custom.yaml"
        original = b"runner:\n  capacity: 7\n  file: .existing-runner\n"
        custom.write_bytes(original)
        existing_cases = [
            (None, "", ["1", ".runner"]), ("4", "", ["4", ".runner"]),
            ("2", "/probe/custom.yaml", ["2", ".existing-runner"]),
            ("02", "", ["2", ".runner"]), ("0008", "", ["8", ".runner"]), ("00", "", None),
            ("0", "", None), ("-1", "", None), ("1.5", "", None), ("2; echo invalid", "", None),
            ("2", "/probe/missing.yaml", None),
        ]
        first_registration_cases = [
            (None, "", ["1", ".runner"]),
            ("02", "/probe/custom.yaml", ["2", ".existing-runner"]),
        ]
        for first, (value, source, expected) in (
            [(False, case) for case in existing_cases]
            + [(True, case) for case in first_registration_cases]
        ):
            overrides = {} if value is None else {"GITEA_RUNNER_CAPACITY": value}
            service = json.loads(render(GITEA_RUNNER_CONFIG=source, **overrides).stdout)["services"]["runner"]
            # Only copy the bootstrap contract. Never include production mounts, credentials or networks.
            args = ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
                    "--tmpfs", "/run/gitea-runner:mode=0700", "-v", f"{fixtures}:/probe:ro",
                    "-e", "GITEA_MAX_REG_ATTEMPTS=1",
                    "-e", "PATH=/probe:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"]
            if first:
                args.extend(["--tmpfs", "/data:mode=0700", "-e", "PROBE_FIRST_REGISTRATION=1"])
            else:
                args.extend(["-v", f"{state}:/data:ro"])
            for key in ("CONFIG_FILE", "GITEA_RUNNER_CAPACITY"):
                args.extend(["-e", key + "=" + service["environment"][key]])
            entry = service["entrypoint"]
            # Compose config escapes literal dollar signs for round-tripping, Docker run does not.
            result = subprocess.run(args + ["--entrypoint", "/bin/sh", service["image"], "-ec",
                                    'umask 027; exec "$@"', "smoke", *entry,
                                    *(c.replace("$$", "$") for c in service["command"])],
                                    capture_output=True, text=True, timeout=20)
            if expected is None:
                error = "config file is missing" if source else "Parallel jobs"
                passed = result.returncode != 0 and not result.stdout and error in result.stderr
            elif first:
                capacity, path = expected
                events = [line for line in result.stdout.splitlines() if line.startswith("register:")]
                passed = (result.returncode == 0 and events == [f"register:{capacity}:/data/{path}"]
                          and result.stdout.splitlines()[-2:] == expected)
            else:
                passed = result.returncode == 0 and result.stdout.splitlines() == expected
            if not passed:
                raise RuntimeError(f"Capacity={value!r}, config={source!r}: exit={result.returncode}, "
                                   f"stdout={result.stdout!r}, stderr={result.stderr!r}")
            if custom.read_bytes() != original:
                raise RuntimeError("Bootstrap modified the original runner configuration")
    print("13 isolated runner capacity scenarios passed")


if __name__ == "__main__":
    main()
