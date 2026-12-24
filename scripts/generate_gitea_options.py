"""Regenerate only the Gitea/Postgres form and the two marked Compose blocks."""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACK = Path("stacks/gitea-postgres/docker-compose.yml")
OPTIONS = ROOT / STACK.parent / "options"
DIGEST = "82dfa7d679ecb8f2199997c1d994d1cd4b1faa88411a8e2c0b1c1d058689ab8f"
ALIASES = {"OPT____APP_NAME": "APP_NAME", "OPT__service__DISABLE_REGISTRATION": "DISABLE_REGISTRATION",
           "OPT__service__REQUIRE_SIGNIN_VIEW": "REQUIRE_SIGNIN_VIEW", "OPT__log__LEVEL": "GITEA_LOG_LEVEL"}
EXAMPLES = {"SMTP_ADDR": "smtp.example.com", "SMTP_PORT": "465", "PROTOCOL": "smtps",
            "FROM": "git@example.com", "ENVELOPE_FROM": "git@example.com", "USER": "git@example.com",
            "SUBJECT_PREFIX": "[Forge]", "SCHEMA": "public", "RUN_USER": "git",
            "WORK_PATH": "/var/lib/gitea", "DEFAULT_UI_LOCATION": "UTC",
            "REGISTER_EMAIL_CONFIRM": "true", "COOKIE_SECURE": "true",
            "TWO_FACTOR_AUTH": "enforced", "MAX_INFLIGHT": "32", "LEVEL": "info",
            "EMAIL_DOMAIN_ALLOWLIST": "example.com", "EMAIL_DOMAIN_BLOCKLIST": "example.net",
            "ALLOWED_HOST_LIST": "git.example.com", "REPLY_TO_ADDRESS": "git@example.com",
            "CUSTOM_SCHEMES": "com.example.app", "GC_ARGS": "--auto",
            "ANSI_CHARSET": "windows-1252", "ACCESS_CONTROL_ALLOW_ORIGIN": "https://git.example.com",
            "MATH_CODE_BLOCK_DETECTION": "inline-dollar,block-dollar",
            "RENDER_OPTIONS_REPO_FILE": "short-issue-pattern", "USER_DISABLED_FEATURES": "deletion",
            "STATIC_URL_PREFIX": "https://static.example.com", "HELO_HOSTNAME": "git.example.com",
            "OPENID_CONNECT_SCOPES": "email,profile", "PROXY_URL": "http://proxy.example.com:8080",
            "CONN_STR": "redis://redis.example.com:6379/0", "SIGNING_EMAIL": "git@example.com",
            "SIGNING_NAME": "Forge", "ALLOWED_TYPES": "image/png", "REQUEST_ID_HEADERS": "X-Request-ID",
            "ACME_EMAIL": "ops@example.com", "REDIRECTOR_USE_PROXY_PROTOCOL": "false",
            "LOCAL_USE_PROXY_PROTOCOL": "false", "USER_LOCATION_MAP_URL": "https://maps.example.com/",
            "PORT": "993", "USERNAME": "git@example.com"}

# The upstream example repeats SSL_MODE under different database backends.
# This stack uses PostgreSQL; HOST likewise needs a section-specific example.
SECTION_EXAMPLES = {
    ("database", "SSL_MODE"): "disable",
    ("cache", "HOST"): "memcached.example.com:11211",
    ("email.incoming", "HOST"): "imap.example.com",
}


def encode(value):
    return value.replace(".", "_0X2E_").replace("-", "_0X2D_")


def inventory():
    source = (OPTIONS / "upstream.ini").read_bytes()
    if hashlib.sha256(source).hexdigest() != DIGEST:
        raise ValueError("Review the upstream version and digest before updating the inventory")
    section, comments, fields = "", [], {}
    for line in source.decode().splitlines():
        header = re.fullmatch(r"\s*;?\s*\[([^]]+)\]\s*", line)
        assignment = re.fullmatch(r"\s*;{0,2}\s*([\w.-]+)\s*=\s*(.*?)\s*", line)
        # Double-semicolon prose also contains enum explanations written as
        # "nickname = use the nickname attribute"; they are not INI keys.
        if assignment and line.lstrip().startswith(";;") and not (
            assignment[1] == "RECORD_USER_SIGNUP_METADATA" or section == "highlight.mapping"
        ):
            assignment = None
        if header:
            section, comments = header[1], []
        elif assignment:
            key, example = assignment.groups()
            for group in (["log.console", "log.file", "log.conn"] if section == "log.%(WriterMode)" else [section]):
                name = f"OPT__{encode(group)}__{encode(key)}"
                label = f"[{group or 'general'}] {key}"
                helptext = " ".join(comments) or f"Set {key} in the {group or 'general'} configuration."
                if (group, key) == ("database", "SSL_MODE"):
                    helptext = ("PostgreSQL connection security: disable, require, or verify-full. "
                                "For verified TLS, configure the server certificate and trusted CA.")
                sample = SECTION_EXAMPLES.get((group, key)) or example or EXAMPLES.get(key)
                if (not example and re.search(r"PASSWD$|PASSWORD$|SECRET$|TOKEN$|SECRET_KEY$|ACCESS_KEY(_ID)?$|ACCOUNT_KEY$|HMAC_KEY$|SITEKEY$", key)):
                    sample = "<your private value>"
                if not sample:
                    # An empty upstream example is itself meaningful. Do not invent a
                    # value for provider-specific formats or TLS algorithm selections.
                    sample = "(empty — use Gitea's automatic or unset behavior)"
                fields.setdefault(name, dict(name=ALIASES.get(name, name), label=label,
                                             description=f"{helptext} Example: {sample}. Leave blank for no override."))
            comments = []
        elif line.startswith(";; ") and not line.startswith(";;;"):
            comments.append(line[3:].strip())
        else:
            comments = []
    return fields


def block(source, name, lines):
    marker = re.compile(rf"^( *)# BEGIN GENERATED {name}\n.*?^\1# END GENERATED {name}$", re.M | re.S)
    def repl(match):
        indent = match[1]
        return "\n".join(indent + line if line else "" for line in
                         [f"# BEGIN GENERATED {name}", *lines, f"# END GENERATED {name}"])
    result, n = marker.subn(repl, source)
    if n != 1:
        raise ValueError(f"Missing or duplicate {name} block")
    return result


def outputs():
    path = ROOT / STACK
    compose = path.read_text()
    managed = set(re.findall(r"^      GITEA__(\w+):", compose, re.M))
    fields = {k: v for k, v in inventory().items() if k[5:] not in managed}
    # Prefills are submitted to Gitea. Never derive them from illustrative INI
    # assignments, help text, or examples (some include endpoints and secrets).
    profile = json.loads((OPTIONS / "form-defaults.json").read_text())
    defaults = {f"OPT__{encode('' if section == 'general' else section)}__{encode(key)}": value
                for section, settings in profile.items() for key, value in settings.items()}
    if defaults.keys() - fields.keys() or not all(isinstance(v, str) for v in defaults.values()):
        raise ValueError("Invalid or obsolete Gitea form default")
    for key, field in fields.items():
        field["default"] = defaults.get(key, "")
    env = [f'{key}: "${{{field["name"]}:-}}"' for key, field in fields.items()]
    compose = block(compose, "FORM", [*env, 'GITEA_EXTRA_OPTIONS: "${GITEA_EXTRA_OPTIONS:-}"'])
    script = (OPTIONS / "apply.sh").read_text().replace("$", "$$").splitlines()
    compose = block(compose, "STARTUP", ["gitea-options:", "  content: |", *["    " + s if s else "" for s in script]])

    catalog = ROOT / "templates.json"
    raw = catalog.read_text()
    template = next(t for t in json.loads(raw)["templates"] if t.get("repository", {}).get("stackfile") == str(STACK))
    before = json.dumps(template, ensure_ascii=False, indent=2)
    core = [f for f in template["env"] if not f["name"].startswith("OPT__")
            and f["name"] not in {*ALIASES.values(), "GITEA_EXTRA_OPTIONS"}]
    for field in core:
        field.setdefault("default", "")
    template["env"] = [*core, *fields.values(), dict(name="GITEA_EXTRA_OPTIONS", default="", label="Additional named Gitea settings",
        description="Use section::key=value pairs separated by &. Encode literal & as %26 and % as %25. Example: git.config::fetch.prune=true. Leave blank for no override.")]
    template["note"] = template["note"].replace("and public registration is disabled by default", "but public registration follows Gitea defaults; explicitly set DISABLE_REGISTRATION=true for a private forge")
    def indent(s):
        return "\n".join("    " + l for l in s.splitlines())
    if raw.count(indent(before)) != 1:
        raise ValueError("Catalog formatting changed; refusing to rewrite unrelated entries")
    return {path: compose, catalog: raw.replace(indent(before), indent(json.dumps(template, ensure_ascii=False, indent=2)))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for file, data in outputs().items():
        if args.check and file.read_text() != data:
            raise SystemExit(f"Regenerate {file.name}")
        if not args.check:
            file.write_text(data)
