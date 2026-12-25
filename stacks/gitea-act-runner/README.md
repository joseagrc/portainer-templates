# Gitea Actions Runner (Docker socket mode)

Use this Linux Docker Standalone template on a **dedicated runner VM** for trusted workflows. It uses the standard Gitea runner image, not Docker-in-Docker. Access to the host Docker socket is effectively root access to the runner host. Do not put it on a shared production server. No published port or Traefik router is needed.

## Before deploying

1. Enable Actions for the target repository. Obtain a registration token from its Actions runner settings; prefer repository scope over organization or instance scope.
2. Paste the token into **Registration token** in Portainer. No host file is required. The token is passed as a container environment variable: restrict access to Portainer and Docker inspection and never share rendered Compose output or commit a real token.
3. Select an existing Docker network (default: `proxy`). Both the runner and the separate job containers must resolve, reach, and trust the TLS certificate of the configured Gitea URL. The runner's network selection does not attach jobs to that network.
4. Select workflow labels that match your workflows' `runs-on`. To customize job networking or other runner settings, prepare a config compatible with the pinned release in the data volume, then set the config field to its container path. Set **Parallel jobs** to the maximum simultaneous jobs per runner (default: `1`; `02` means `2`). No config file is needed. On startup, the template sets `runner.capacity` in a private temporary config and hands it to the official entrypoint. If you supply a custom config, its other settings are retained and the original file is not modified. On upgrade, enter your previous capacity explicitly if it was not 1. Jobs share host CPU, memory and disk; size the limit accordingly.
5. After deployment, confirm the runner is online in Gitea's Actions settings and run a trusted checkout workflow. A running container alone does not prove that registration, DNS, or job execution works.

## Existing installations and rollback

Stop the old runner and back up its entire data volume (including the sensitive `.runner` identity and any `config.yaml`) and the old stack settings. Keep the stack name and volume to retain the identity; never start two runners with the same identity. If upgrading from the file-based template, enter the registration token itself instead of the old host path. Keep the previous token file protected if you need it for rollback. Do not carry the old DinD image/tag overrides forward. Review any old config before opting in; the new default does not force job DNS or place jobs on the proxy network.

For a major-version upgrade, first test with a separate volume and repository-scoped registration on a dedicated test host. To roll back, stop the new runner and restore the old stack settings and volume backup together. Never delete a production identity to force a retry.

[Docker installation](https://docs.gitea.com/runner/installation/docker/) · [Registration](https://docs.gitea.com/runner/registration/) · [Workflow labels](https://docs.gitea.com/runner/labels/)
