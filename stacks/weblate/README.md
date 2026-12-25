# Weblate behind Traefik

This Portainer template targets **new Docker Standalone deployments** with Traefik's Docker provider, an existing HTTPS entrypoint named `websecure`, and a configured certificate resolver. It does not redeploy Traefik, install a host firewall, or change existing stacks.

## 1. Prepare a dedicated ingress bridge

Choose an unused IPv4 subnet that does not overlap your LAN, VPN or Docker networks. The example below matches the form defaults. Run this once on the Docker endpoint hosting both stacks:

```sh
docker network create --driver bridge --subnet 172.30.240.0/29 \
  --gateway 172.30.240.1 --ip-range 172.30.240.4/30 weblate-ingress
```

Reserve `.2` for Traefik and `.3` for Weblate outside the automatic allocation pool. In **Traefik's own stack**, add the external network to the Traefik service, preserving all its existing networks, default gateway, routers, certificates and configuration. Merge the following example into that Compose file (the example assumes the existing network is called `proxy`):

```yaml
services:
  traefik:
    networks:
      proxy: {}
      weblate-ingress:
        ipv4_address: 172.30.240.2
        gw_priority: -1
networks:
  weblate-ingress:
    external: true
    name: weblate-ingress
```

Alternatively, include [the additive Compose override](traefik.ingress.override.yml) in the existing Traefik project; do not deploy it as a separate stack. The override assumes the service is named `traefik`. Use the same network name and proxy IP in both projects.

Keep the existing top-level definition of `proxy`. A one-time `docker network connect` alone is not persistent across Traefik recreation. Never use a general-purpose proxy network here or allow untrusted workloads to join the bridge. Give each additional Weblate installation its own subnet, network name, addresses, and volume names.

## 2. Deploy from the Portainer form

Set the **public hostname** to a bare DNS name such as `translate.example.com`; point DNS at Traefik. Do not include a scheme, port or path. This one value controls routing, the canonical site and allowed hosts. Set the certificate resolver to the one configured on your Traefik instance. Supply unique PostgreSQL, Redis and Weblate administrator passwords, the desired email addresses, and persistent volume names. The three ingress fields must match step 1.

Use Docker Engine and a Compose implementation supporting named-volume file subpaths and completed-service dependencies. An offline, one-shot initializer reads the stock Nginx template from the selected Weblate image and generates a guarded version in a project-scoped volume. It exits before Weblate starts. Do not skip it. Unsupported listener templates fail initialization instead of falling back to an unrestricted listener. Retest this initialization when changing the image tag.

Weblate binds port 8080 to its ingress address and loopback for health checks, **not** to the PostgreSQL/Redis interface. No service publishes a host port. Nginx admits the original Traefik peer (or loopback), not an address claimed in a request header. Weblate uses HTTPS and trusts the forwarded scheme; CSRF protection stays enabled. Hosts with Docker administration rights remain trusted. This is application-level peer validation, not a host TCP firewall.

## 3. Verify

- Inspect the dedicated network: only Traefik and Weblate should be attached, at the configured addresses. PostgreSQL and Redis should only be on the internal backend.
- Open `https://<hostname>/accounts/login/`: expect a login form and HTTP 200, not a redirect loop. From a fresh browser session submit the form; a valid form token must not produce an origin-check error. A submission lacking a CSRF token must still fail.
- Verify that a connection from the cache container to Weblate's **backend** address on 8080 is refused. If the public login fails, check the initializer exit status, the two reserved addresses, trusted proxy headers and the Traefik network label before changing security settings.

References: [Weblate Docker HTTPS settings](https://docs.weblate.org/en/latest/admin/install/docker.html#envvar-WEBLATE_SECURE_PROXY_SSL_HEADER) and [Compose service networks](https://docs.docker.com/reference/compose-file/services/#networks).
