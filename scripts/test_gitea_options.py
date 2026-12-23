"""Portainer form and Compose contracts for Gitea's advanced settings."""
import json
import unittest
from test_gitea_postgres import ROOT, STACK, render


class AdvancedOptions(unittest.TestCase):
    def test_form(self):
        entry = next(t for t in json.loads((ROOT / "templates.json").read_text())["templates"]
                     if t.get("repository", {}).get("stackfile") == STACK)
        fields = [f for f in entry["env"] if f["name"].startswith("OPT__")]
        self.assertGreater(len(fields), 750)
        self.assertEqual(len(fields), len({f['name'] for f in fields}))
        for f in fields:
            self.assertNotIn("default", f)
            self.assertIn("Example:", f["description"])

    def test_values(self):
        result = render(OPT__mailer__ENABLED="false", OPT__mailer__SMTP_PORT="0",
                        OPT__mailer__SUBJECT_PREFIX="a $prefix with spaces")
        self.assertEqual(result.returncode, 0, result.stderr)
        env = json.loads(result.stdout)["services"]["gitea"]["environment"]
        self.assertEqual(env["OPT__mailer__ENABLED"], "false")
        self.assertEqual(env["OPT__mailer__SMTP_PORT"], "0")
        self.assertEqual(env["OPT__mailer__SUBJECT_PREFIX"].replace("$$", "$"), "a $prefix with spaces")
        self.assertEqual(env["OPT__mailer__USER"], "")
