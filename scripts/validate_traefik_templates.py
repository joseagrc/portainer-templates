#!/usr/bin/env python3
"""Static checks for Portainer templates that are exposed through Traefik."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STACKS = ROOT / "stacks"
TEMPLATES_JSON = ROOT / "templates.json"

TRAEFIK_OBJECT_RE = re.compile(
    r"traefik\.http\.(?:routers|services|middlewares)\.([^.=:\s]+)"
)

ALLOW_STATIC_OBJECTS = {
    # Shared middlewares that are expected to be provided by Traefik file config.
    "security@file",
    "hsts@file",
    "compression_https@file",
    "rate-limit-strict@file",
}

ALLOW_HOST_PORT_TEMPLATES = {
    # Non-HTTP or special-purpose templates where host ports are expected.
    "traefik",
    "wireguard",
    "pi-hole",
    "gitlab-ce",
    "gitea",
    "gitea-postgres",  # Direct Git SSH only; HTTP remains behind Traefik.
    "forgejo",
    "gnuhealth",
    "macos",
    "windows",
    "zabbix",
    "wazuh",
    "openldap",
    "haproxy",
    "nextcloudaio",
}

PORTS_SECTION_RE = re.compile(r"(?m)^[ \t]+ports:\s*$")


def iter_compose_files() -> list[Path]:
    return sorted(STACKS.glob("*/docker-compose.yml"))


def line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def validate_weblate_ingress(path: Path) -> list[str]:
    """Check the resolved service/network relationship, not a label substring."""
    rel = path.relative_to(ROOT).as_posix()
    templates = json.loads(TEMPLATES_JSON.read_text(encoding="utf-8"))["templates"]
    entries = [t for t in templates if (t.get("repository") or {}).get("stackfile") == rel]
    if len(entries) != 1:
        return [f"{rel}: expected one Weblate catalog entry."]
    values = {e["name"]: str(e.get("default", "validation-only")) for e in entries[0]["env"]}
    default = next((e.get("default") for e in entries[0]["env"] if e["name"] == "WEBLATE_INGRESS_NETWORK"), None)
    if not default or default.strip().lower() == "proxy":
        return [f"{rel}: Weblate requires a dedicated ingress network, not the shared proxy."]
    # A non-default value catches hard-coded labels and mismatched interpolation.
    name = "weblate-validation-ingress"
    values["WEBLATE_INGRESS_NETWORK"] = name
    try:
        result = subprocess.run(
            ["docker", "compose", "-p", "weblate-validation", "-f", str(path), "config", "--format", "json"],
            env={**os.environ, **values}, capture_output=True, text=True, check=True, timeout=30,
        )
        spec = json.loads(result.stdout)
        app = spec["services"]["weblate"]
        ingress = spec["networks"]["ingress"]
        if (app["labels"].get("traefik.docker.network") == name
                and set(app["networks"]) == {"backend", "ingress"}
                and ingress.get("name") == name and ingress.get("external") is True
                and all("ingress" not in svc.get("networks", {}) for key, svc in spec["services"].items() if key != "weblate")):
            return []
    except (KeyError, ValueError, OSError, subprocess.SubprocessError):
        pass
    return [f"{rel}: Weblate must use its dedicated external WEBLATE_INGRESS_NETWORK for both attachment and Traefik routing."]


def validate_file(path: Path) -> list[str]:
    rel = path.relative_to(ROOT)
    template_name = path.parent.name
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []

    is_weblate = rel.as_posix() == "stacks/weblate/docker-compose.yml"
    if is_weblate:
        errors.extend(validate_weblate_ingress(path))

    if "traefik.enable" in text:
        if not is_weblate and not re.search(r"traefik\.docker\.network[:=]\s*\$\{(?:PROXY_)?NETWORK", text):
            errors.append(f"{rel}: Traefik-enabled template should set traefik.docker.network from NETWORK.")

        for match in TRAEFIK_OBJECT_RE.finditer(text):
            object_name = match.group(1)
            if object_name in ALLOW_STATIC_OBJECTS:
                continue
            if "${COMPOSE_PROJECT_NAME" not in object_name:
                errors.append(
                    f"{rel}:{line_number(text, match.start())}: Traefik object '{object_name}' "
                    "must include ${COMPOSE_PROJECT_NAME...} to support multiple instances."
                )

        if PORTS_SECTION_RE.search(text) and template_name not in ALLOW_HOST_PORT_TEMPLATES:
            errors.append(
                f"{rel}: Traefik-enabled HTTP templates should not publish host ports; "
                "use Traefik labels instead or add a justified exception."
            )

    for idx, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped.startswith("container_name:"):
            continue
        if "${COMPOSE_PROJECT_NAME" not in stripped:
            errors.append(f"{rel}:{idx}: container_name must be omitted or derived from COMPOSE_PROJECT_NAME.")

    return errors


def validate_templates_index() -> list[str]:
    errors: list[str] = []
    data = json.loads(TEMPLATES_JSON.read_text(encoding="utf-8"))
    seen_ids: dict[int, str] = {}

    for template in data.get("templates", []):
        template_id = template.get("id")
        title = template.get("title", "<untitled>")

        if template_id in seen_ids:
            errors.append(
                f"templates.json: duplicate template id {template_id} used by "
                f"'{seen_ids[template_id]}' and '{title}'."
            )
        seen_ids[template_id] = title

        stackfile = (template.get("repository") or {}).get("stackfile")
        if stackfile and not (ROOT / stackfile).is_file():
            errors.append(f"templates.json: template '{title}' references missing stackfile '{stackfile}'.")

    return errors


def main() -> int:
    errors: list[str] = []
    errors.extend(validate_templates_index())
    for compose_file in iter_compose_files():
        errors.extend(validate_file(compose_file))

    if errors:
        print("Traefik template validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Traefik template validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
