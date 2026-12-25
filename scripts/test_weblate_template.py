"""Check the Weblate Portainer form and its rendered Compose contract."""
import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT / "stacks/weblate/docker-compose.yml"


class WeblateTemplate(unittest.TestCase):
    def test_ingress_and_https(self):
        template, = (t for t in json.loads((ROOT / "templates.json").read_text())["templates"] if t["title"] == "Weblate")
        values = {e["name"]: str(e.get("default", "test-only")) for e in template["env"]}
        values["WEBLATE_SITE_DOMAIN"] = "translate.example.test"
        self.assertNotIn("WEBLATE_ALLOWED_HOSTS", values)
        spec = json.loads(subprocess.check_output(
            ["docker", "compose", "-p", "weblate-test", "-f", str(STACK), "config", "--format", "json"],
            env={**os.environ, **values}))
        services = spec["services"]
        app = services["weblate"]
        env = app["environment"]
        self.assertEqual(env["WEBLATE_ALLOWED_HOSTS"], values["WEBLATE_SITE_DOMAIN"])
        self.assertEqual(env["WEBLATE_ENABLE_HTTPS"], "1")
        self.assertEqual(env["WEBLATE_SECURE_PROXY_SSL_HEADER"], "HTTP_X_FORWARDED_PROTO,https")
        self.assertFalse(app.get("ports"))
        self.assertEqual(set(app["networks"]), {"backend", "ingress"})
        self.assertEqual(app["labels"]["traefik.docker.network"], spec["networks"]["ingress"]["name"])
        self.assertEqual(spec["networks"]["ingress"]["name"], values["WEBLATE_INGRESS_NETWORK"])
        self.assertTrue(spec["networks"]["ingress"]["external"])
        self.assertEqual(app["networks"]["ingress"]["ipv4_address"], values["WEBLATE_INGRESS_IP"])
        for name in ("database", "cache"):
            self.assertEqual(set(services[name]["networks"]), {"backend"})
        self.assertTrue(spec["networks"]["backend"]["internal"])
        self.assertEqual(app["depends_on"]["ingress-config"]["condition"], "service_completed_successfully")
        self.assertEqual(services["ingress-config"]["image"], app["image"])


if __name__ == "__main__":
    unittest.main()
