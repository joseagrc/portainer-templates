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
    env.update(GITEA_INSTANCE_URL="https://git.example.org", GITEA_RUNNER_TOKEN_FILE="/etc/runner/token")
    env.update(overrides)
    return subprocess.run(["docker", "compose", "--env-file", "/dev/null", "-f", str(ROOT / STACK),
                           "config", "--format", "json"], env=env, capture_output=True, text=True)


class RunnerTemplate(unittest.TestCase):
    def test_defaults_and_mounts(self):
        defaults = {i["name"]: i["default"] for i in ENTRY["env"] if "default" in i}
        service = json.loads(render().stdout)["services"]["runner"]
        self.assertEqual(service, json.loads(render(**defaults).stdout)["services"]["runner"])
        self.assertEqual(service["image"], "docker.io/gitea/runner:6.2.1")
        self.assertIsNone(service.get("entrypoint"))
        self.assertIsNone(service.get("command"))
        self.assertFalse(any(service.get(key) for key in ("privileged", "ports", "dns")))
        mounts = {v["target"]: v for v in service["volumes"]}
        self.assertEqual(mounts["/data"]["source"], "data")
        self.assertEqual(mounts["/var/run/docker.sock"]["source"], "/var/run/docker.sock")
        env = service["environment"]
        secret = mounts[env["GITEA_RUNNER_REGISTRATION_TOKEN_FILE"]]
        self.assertTrue(secret["read_only"])
        self.assertEqual(secret["source"], "/etc/runner/token")
        self.assertNotIn("GITEA_RUNNER_REGISTRATION_TOKEN", env)

    def test_required_settings(self):
        for key in ("GITEA_INSTANCE_URL", "GITEA_RUNNER_TOKEN_FILE"):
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
