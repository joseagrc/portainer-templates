# Gitea Actions Runner (Docker socket mode)

Use this Linux Docker Standalone template on a **dedicated runner VM** for trusted workflows. It uses the standard Gitea runner image, not Docker-in-Docker. Access to the host Docker socket is effectively root access to the runner host. Do not put it on a shared production server. No published port or Traefik router is needed.

## Before deploying

1. Enable Actions for the target repository. Obtain a registration token from its Actions runner settings; prefer repository scope over organization or instance scope.
2. On the Portainer **Docker endpoint**, save the token in a regular file (for example, `/etc/gitea-runner/registration-token`). Limit file access to the operator and the container user. Keep it outside Git. Enter only the absolute file path in Portainer; never paste the token into the form.
3. Select an existing Docker network (default: `proxy`). Both the runner and the separate job containers must resolve, reach, and trust the TLS certificate of the configured Gitea URL. The runner's network selection does not attach jobs to that network.
4. Select workflow labels that match your workflows' `runs-on`. To customize job networking or other runner settings, prepare a config compatible with the pinned release in the data volume, then set the config field to its container path. By default, the template neither generates nor loads a custom config.
5. After deployment, confirm the runner is online in Gitea's Actions settings and run a trusted checkout workflow. A running container alone does not prove that registration, DNS, or job execution works.

## Existing installations and rollback

Stop the old runner and back up its entire data volume (including the sensitive `.runner` identity and any `config.yaml`) and the old stack settings. Keep the stack name and volume to retain the identity; never start two runners with the same identity. The old inline token field is replaced by the token file path. Do not carry the old DinD image/tag overrides forward. Review any old config before opting in; the new default does not force job DNS or place jobs on the proxy network.

For a major-version upgrade, first test with a separate volume and repository-scoped registration on a dedicated test host. To roll back, stop the new runner and restore the old stack settings and volume backup together. Never delete a production identity to force a retry.

[Docker installation](https://docs.gitea.com/runner/installation/docker/) · [Registration](https://docs.gitea.com/runner/registration/) · [Workflow labels](https://docs.gitea.com/runner/labels/)
