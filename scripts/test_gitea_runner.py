"""Check the Portainer runner contract without deploying a stack."""
import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACK = "stacks/gitea-act-runner/docker-compose.yml"
ENTRY = next(t for t in json.loads((ROOT / "templates.json").read_text())["templates"]
             if t.get("repository", {}).get("stackfile") == STACK)


def render(**overrides):
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "DOCKER_CONFIG")}
    env.update(GITEA_INSTANCE_URL="https://git.example.org", GITEA_RUNNER_REGISTRATION_TOKEN="test-only-token")
    env.update(overrides)
    return subprocess.run(["docker", "compose", "--env-file", "/dev/null", "-f", str(ROOT / STACK),
                           "config", "--format", "json"], env=env, capture_output=True, text=True)


class RunnerTemplate(unittest.TestCase):
    def test_defaults_and_mounts(self):
        defaults = {i["name"]: i["default"] for i in ENTRY["env"] if "default" in i}
        service = json.loads(render().stdout)["services"]["runner"]
        self.assertEqual(service, json.loads(render(**defaults).stdout)["services"]["runner"])
        self.assertEqual(service["image"], "docker.io/gitea/runner:6.2.1")
        self.assertEqual(service["entrypoint"][:2], ["/sbin/tini", "--"])
        self.assertTrue(service["command"][0].rstrip().endswith("exec run.sh"))
        self.assertFalse(any(service.get(key) for key in ("privileged", "ports", "dns")))
        mounts = {v["target"]: v for v in service["volumes"]}
        self.assertEqual(mounts["/data"]["source"], "data")
        self.assertEqual(mounts["/var/run/docker.sock"]["source"], "/var/run/docker.sock")
        env = service["environment"]
        self.assertEqual(set(mounts), {"/data", "/var/run/docker.sock"})
        self.assertEqual(env["GITEA_RUNNER_REGISTRATION_TOKEN"], "test-only-token")
        self.assertNotIn("GITEA_RUNNER_REGISTRATION_TOKEN_FILE", env)

    def test_runtime_config_tmpfs_is_private(self):
        result = render()
        self.assertEqual(result.returncode, 0, result.stderr)
        runner = json.loads(result.stdout)["services"]["runner"]
        target = "/run/gitea-runner"
        options = [mount.partition(":")[2] for mount in runner.get("tmpfs", [])
                   if mount.partition(":")[0] == target]
        self.assertEqual(len(options), 1, f"Expected exactly one tmpfs at {target}")
        modes = [opt for opt in options[0].split(",") if opt.startswith("mode=")]
        self.assertIn(modes, (["mode=0700"], ["mode=700"]), f"Expected mode 0700 at {target}")

    def test_parallel_jobs(self):
        fields = [item for item in ENTRY["env"] if item["name"] == "GITEA_RUNNER_CAPACITY"]
        self.assertEqual([item.get("default") for item in fields], ["1"])
        for overrides, expected in (({}, "1"), ({"GITEA_RUNNER_CAPACITY": ""}, "1"),
                                    ({"GITEA_RUNNER_CAPACITY": "4"}, "4")):
            with self.subTest(overrides=overrides):
                env = json.loads(render(**overrides).stdout)["services"]["runner"]["environment"]
                self.assertEqual(env["GITEA_RUNNER_CAPACITY"], expected)

    def test_catalog_token_field(self):
        fields = [item for item in ENTRY["env"] if "TOKEN" in item["name"]]
        self.assertEqual([item["name"] for item in fields], ["GITEA_RUNNER_REGISTRATION_TOKEN"])
        self.assertFalse(fields[0].get("default"))
        self.assertIn("GITEA_INSTANCE_URL", [item["name"] for item in ENTRY["env"]])

    def test_required_settings(self):
        for key in ("GITEA_INSTANCE_URL", "GITEA_RUNNER_REGISTRATION_TOKEN"):
            with self.subTest(key=key):
                result = render(**{key: ""})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)

    def test_custom_settings(self):
        cfg = json.loads(render(RUNNER_NAME="ci-one", NETWORK="ci-net", GITEA_RUNNER_LABELS="example",
                                GITEA_RUNNER_CONFIG="/data/custom.yaml").stdout)
        self.assertEqual(cfg["networks"]["default"]["name"], "ci-net")
        env = cfg["services"]["runner"]["environment"]
        self.assertEqual((env["GITEA_RUNNER_NAME"], env["GITEA_RUNNER_LABELS"], env["CONFIG_FILE"]),
                         ("ci-one", "example", "/data/custom.yaml"))


if __name__ == "__main__":
    unittest.main()
