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
            self.assertIsInstance(f["default"], str)
            self.assertIn("Example:", f["description"])

    def test_portainer_prefills(self):
        entry = next(t for t in json.loads((ROOT / "templates.json").read_text())["templates"]
                     if t.get("repository", {}).get("stackfile") == STACK)
        defaults = {field["name"]: field["default"] for field in entry["env"]}
        for key, expected in {
            "TRAEFIK_ENTRYPOINT": "websecure", "OPT__database__SSL_MODE": "disable",
            "OPT__mailer__ENABLED": "false", "OPT__database__MAX_OPEN_CONNS": "0",
            "OPT__cache__ADAPTER": "memory", "OPT__cache__HOST": "",
            "OPT__mailer__SMTP_ADDR": "", "OPT__mailer__PASSWD": "",
            "OPT__security__SECRET_KEY_URI": "", "OPT__service_0X2E_explore__REQUIRE_SIGNIN_VIEW": "",
            "DATABASE_PASSWORD": "", "DATABASE_ADMIN_PASSWORD": "", "GITEA_URL": "",
            "GITEA_EXTRA_OPTIONS": "",
        }.items():
            self.assertEqual(defaults[key], expected, key)
        defaults.update(GITEA_URL="git.example.test", DATABASE_PASSWORD="test-app",
                        DATABASE_ADMIN_PASSWORD="test-admin")
        result = render(**defaults)
        self.assertEqual(result.returncode, 0, result.stderr)
        env = json.loads(result.stdout)["services"]["gitea"]["environment"]
        self.assertEqual(env["OPT__mailer__ENABLED"], "false")
        self.assertEqual(env["OPT__database__MAX_OPEN_CONNS"], "0")
        self.assertEqual(env["OPT__cache__HOST"], "")

    def test_repository_creation_quota_inheritance_and_overrides(self):
        entry = next(t for t in json.loads((ROOT / "templates.json").read_text())["templates"]
                     if t.get("repository", {}).get("stackfile") == STACK)
        prefix = "OPT__repository__"
        names = [prefix + key for key in ("MAX_CREATION_LIMIT", "USER_MAX_CREATION_LIMIT",
                                          "ORG_MAX_CREATION_LIMIT")]
        defaults = {f["name"]: f["default"] for f in entry["env"] if f["name"] in names}
        self.assertEqual([defaults[n] for n in names], ["-1", "", ""])
        for user, org in (("", ""), ("3", ""), ("", "0"), ("3", "-1")):
            with self.subTest(user=user, org=org):
                submitted = defaults | {names[0]: "10"}
                submitted.update({n: v for n, v in zip(names[1:], (user, org)) if v})
                result = render(**submitted)
                self.assertEqual(result.returncode, 0, result.stderr)
                env = json.loads(result.stdout)["services"]["gitea"]["environment"]
                self.assertEqual([env[n] for n in names], ["10", user, org])

    def option_help(self, section, key):
        entry = next(t for t in json.loads((ROOT / "templates.json").read_text())["templates"]
                     if t.get("repository", {}).get("stackfile") == STACK)
        field = next(f for f in entry["env"] if f["label"] == f"[{section}] {key}")
        self.assertIsInstance(field["default"], str)
        return field["description"]

    def test_ssl_mode_uses_postgres_example(self):
        help_text = self.option_help("database", "SSL_MODE")
        self.assertIn("Example: disable. Leave blank", help_text)
        self.assertIn("verify-full", help_text)
        self.assertNotIn("skip-verify", help_text)

    def test_host_examples_match_their_sections(self):
        self.assertIn("Example: memcached.example.com:11211. Leave blank",
                      self.option_help("cache", "HOST"))
        self.assertIn("Example: imap.example.com. Leave blank",
                      self.option_help("email.incoming", "HOST"))

    def test_values(self):
        result = render(OPT__mailer__ENABLED="false", OPT__mailer__SMTP_PORT="0",
                        OPT__mailer__SUBJECT_PREFIX="a $prefix with spaces")
        self.assertEqual(result.returncode, 0, result.stderr)
        env = json.loads(result.stdout)["services"]["gitea"]["environment"]
        self.assertEqual(env["OPT__mailer__ENABLED"], "false")
        self.assertEqual(env["OPT__mailer__SMTP_PORT"], "0")
        self.assertEqual(env["OPT__mailer__SUBJECT_PREFIX"].replace("$$", "$"), "a $prefix with spaces")
        self.assertEqual(env["OPT__mailer__USER"], "")
