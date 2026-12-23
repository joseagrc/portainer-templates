"""Contract tests: render the stack locally without contacting a Docker daemon."""
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACK = "stacks/gitea-postgres/docker-compose.yml"


def render(*options, **overrides):
    env = dict(PATH=os.environ["PATH"], COMPOSE_PROJECT_NAME="forge-test",
               GITEA_URL="git.example.test", DATABASE_PASSWORD="test-app",
               DATABASE_ADMIN_PASSWORD="test-admin",
               NETWORK="edge-test")
    env.update(overrides)
    return subprocess.run(["docker", "compose", "--env-file", "/dev/null",
                           "-f", STACK, "config", *options, "--format", "json"],
                          env=env, cwd=ROOT, capture_output=True, text=True)


class StackContract(unittest.TestCase):
    def setUp(self):
        result = render()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.model = json.loads(result.stdout)

    def test_storage(self):
        db = self.model["services"]["db"]
        self.assertIn(("db", "/var/lib/postgresql"),
                      [(v["source"], v["target"]) for v in db["volumes"]])
        self.assertFalse(db.get("ports"))
        self.assertEqual(set(db["networks"]), {"internal"})

    def test_database_alias_is_project_scoped(self):
        for project in ("forge-test", "second-forge"):
            with self.subTest(project=project):
                result = render(COMPOSE_PROJECT_NAME=project)
                self.assertEqual(result.returncode, 0, result.stderr)
                services = json.loads(result.stdout)["services"]
                alias = f"{project}-db"
                self.assertIn(alias, services["db"]["networks"]["internal"]["aliases"])
                self.assertEqual(services["gitea"]["environment"]["GITEA__database__HOST"],
                                 f"{alias}:5432")

    def test_router(self):
        labels = self.model["services"]["gitea"]["labels"]
        self.assertEqual(labels["traefik.http.routers.forge-test.rule"], "Host(`git.example.test`)")
        self.assertEqual(labels["traefik.http.services.forge-test.loadbalancer.server.port"], "3000")
        self.assertEqual(labels["traefik.docker.network"], "edge-test")

    def test_only_advertised_ssh_port_is_published(self):
        for override, expected in (({}, 2222), ({"GITEA_SSH_PORT": "32222"}, 32222)):
            with self.subTest(port=expected):
                result = render(**override)
                self.assertEqual(result.returncode, 0, result.stderr)
                services = json.loads(result.stdout)["services"]
                published = [(name, int(port["published"]), port["target"], port["protocol"])
                             for name, service in services.items() for port in service.get("ports", [])]
                self.assertEqual(published, [("gitea", expected, 22, "tcp")])
                settings = services["gitea"]["environment"]
                self.assertEqual(int(settings["GITEA__server__SSH_PORT"]), expected)
                self.assertEqual(int(settings["GITEA__server__SSH_LISTEN_PORT"]), 22)

    def test_no_external_gitea_env_file(self):
        result = render("--no-env-resolution")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("env_file", json.loads(result.stdout)["services"]["gitea"])

    def test_database_readiness_uses_application_login(self):
        db = self.model["services"]["db"]
        probe = db["healthcheck"]["test"][1]
        for token in ("psql", "APP_DB_USER", "APP_DB_PASSWORD", "POSTGRES_DB",
                      "datdba", "has_schema_privilege"):
            self.assertIn(token, probe)
        self.assertNotIn("POSTGRES_PASSWORD", probe)

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("initdb", "pg_ctl", "psql"))
                         and os.geteuid() != 0, "requires local PostgreSQL tools and non-root user")
    def test_readiness_for_mixed_case_owner(self):
        with tempfile.TemporaryDirectory() as scratch:
            cluster = str(Path(scratch) / "data")
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = str(listener.getsockname()[1])
            env = dict(PATH=os.environ["PATH"], PGPORT=port, PGHOST=scratch,
                       APP_DB_USER="GiteaApp", APP_DB_PASSWORD="local-fixture",
                       POSTGRES_DB="forge")
            def run(*args, **kwargs):
                return subprocess.run(args, env=env, check=True, capture_output=True,
                                      text=True, **kwargs)

            run("initdb", "-D", cluster, "-U", "postgres", "--auth-host=scram-sha-256",
                "--auth-local=trust")
            run("pg_ctl", "-D", cluster, "-l", str(Path(scratch) / "server.log"),
                "-o", f"-k '{scratch}' -h 127.0.0.1 -p {port}", "-w", "start")
            try:
                run("psql", "-X", "-U", "postgres", "-d", "postgres",
                    "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE forge")
                run("psql", "-X", "-U", "postgres", "-d", "forge", "-v", "ON_ERROR_STOP=1",
                    input=self.model["configs"]["init_app_role"]["content"])
                with self.subTest(condition="duplicate role bootstrap does not log credentials"):
                    # Use a one-time marker and never include captured logs in assertion output.
                    marker = secrets.token_hex(24)
                    attempt = subprocess.run(
                        ["psql", "-X", "-U", "postgres", "-d", "forge", "-v", "ON_ERROR_STOP=1"],
                        env=dict(env, APP_DB_PASSWORD=marker, LC_ALL="C"),
                        input=self.model["configs"]["init_app_role"]["content"],
                        capture_output=True, text=True)
                    self.assertEqual(attempt.returncode, 3)
                    self.assertTrue('role "GiteaApp" already exists' in attempt.stderr)
                    logs = (Path(scratch) / "server.log").read_text()
                    self.assertTrue('role "GiteaApp" already exists' in logs)
                    self.assertFalse(marker in logs, "bootstrap password appeared in PostgreSQL log")
                    self.assertFalse(marker in attempt.stderr + attempt.stdout,
                                     "bootstrap password appeared in client output")
                # Compose config escapes dollars; libpq routes db to our loopback fixture.
                probe = self.model["services"]["db"]["healthcheck"]["test"][1].replace("$$", "$")
                def check_ready(expected, message="", **overrides):
                    result = subprocess.run(
                        ["sh", "-c", probe], capture_output=True, text=True,
                        env=dict(env, PGHOSTADDR="127.0.0.1", **overrides))
                    self.assertEqual(result.returncode == 0, expected)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr.strip(), message)

                def admin(sql):
                    run("psql", "-X", "-U", "postgres", "-d", "forge",
                        "-v", "ON_ERROR_STOP=1", "-c", sql)

                check_ready(True)
                with self.subTest(condition="incorrect password"):
                    check_ready(False, "database connection or query failed", APP_DB_PASSWORD="incorrect-fixture")
                    check_ready(True)
                with self.subTest(condition="wrong owner with otherwise sufficient privileges"):
                    # One psql -c per pair: setup and restoration are each atomic.
                    admin('GRANT USAGE, CREATE ON SCHEMA public TO "GiteaApp"; '
                          'ALTER DATABASE forge OWNER TO postgres')
                    try:
                        check_ready(False, "application role is not the database owner")
                    finally:
                        admin('ALTER DATABASE forge OWNER TO "GiteaApp"; '
                              'REVOKE USAGE, CREATE ON SCHEMA public FROM "GiteaApp"')
                    check_ready(True)
                for privilege in ("USAGE", "CREATE"):
                    with self.subTest(missing_schema_privilege=privilege):
                        # USAGE is granted to PUBLIC too; remove both grant paths.
                        admin(f"REVOKE {privilege} ON SCHEMA public FROM PUBLIC, pg_database_owner")
                        try:
                            check_ready(False, f"missing {privilege} on public schema")
                        finally:
                            # Restore the initial ACL: PUBLIC had USAGE, never CREATE.
                            grantees = "pg_database_owner, PUBLIC" if privilege == "USAGE" else "pg_database_owner"
                            admin(f"GRANT {privilege} ON SCHEMA public TO {grantees}")
                        check_ready(True)
            finally:
                run("pg_ctl", "-D", cluster, "-w", "-m", "fast", "stop")

    def test_catalog(self):
        import re
        entries = json.loads((ROOT / "templates.json").read_text())["templates"]
        matches = [e for e in entries if e.get("repository", {}).get("stackfile") == STACK]
        self.assertEqual(len(matches), 1)
        inputs = {e["name"] for e in matches[0]["env"]}
        self.assertEqual(inputs, set(re.findall(r"(?<!\$)\$\{(\w+)", (ROOT / STACK).read_text())))

    def test_default_images_match_portainer_catalog(self):
        entries = json.loads((ROOT / "templates.json").read_text())["templates"]
        entry = next(e for e in entries if e.get("repository", {}).get("stackfile") == STACK)
        defaults = {field["name"]: field["default"] for field in entry["env"] if "default" in field}
        for service, prefix in (("gitea", "GITEA"), ("db", "DATABASE")):
            with self.subTest(service=service):
                expected = defaults[f"{prefix}_IMAGE"] + ":" + defaults[f"{prefix}_TAG"]
                self.assertEqual(self.model["services"][service]["image"], expected)

    def test_required_settings(self):
        for name in ("DATABASE_PASSWORD", "DATABASE_ADMIN_PASSWORD", "GITEA_URL"):
            with self.subTest(name=name):
                self.assertNotEqual(render(**{name: ""}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
