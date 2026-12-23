# Gitea + PostgreSQL for Portainer
For **new Docker Standalone installations** with the Traefik Docker provider.
Use a Compose implementation that supports inline `configs.content` (Compose 2.23.1+).
The catalog form exposes all stack inputs; passwords have no defaults.

1. Point the public DNS hostname to Traefik and create or reuse its external Docker network. Set
   `NETWORK`, `TRAEFIK_ENTRYPOINT` and `TRAEFIK_CERT_RESOLVER` to the actual Traefik settings.
   Use a unique stack name, router name and available SSH host port per instance. Portainer's `GITEA_SSH_PORT` sets both the published
   port and the port advertised in clone URLs (default `2222`). Rootless Gitea listens on
   container port `22` with no capabilities; the low-port threshold is set only in its
   private network namespace. Do not change the host sysctl or enable privileged mode.
2. Set `GITEA_URL` to the bare public hostname. Supply two distinct, generated passwords from
   your password manager. The app role owns its database but is not a cluster superuser.
   Environment variables are visible to privileged Docker/Portainer operators; restrict access.
   Changing initial credentials in the form does not rotate an existing PostgreSQL role.
3. Deploy, wait for healthy services, then use the Gitea container's private Portainer console:
   `gitea --config /etc/gitea/app.ini admin user create --username forgeadmin --email YOUR_EMAIL --admin --random-password --must-change-password`.
   Store the generated password privately. Sign in over HTTPS and enroll MFA. Do not publish the installer.
4. Verify the HTTPS certificate and clone/push a disposable repository via HTTPS and SSH.
   Traefik terminates HTTPS; SSH bypasses Traefik. Allow the SSH port through the host firewall
   only for intended clients. Never expose port 5432 or the Gitea HTTP port.

## Recover an interrupted first start

Keep Gitea stopped. Do not delete volumes or run `down -v`. The PostgreSQL entrypoint
does not replay initialization SQL on a populated data directory. Confirm the stack name,
database name, role and volume match this installation. Stop if the volume is unfamiliar
or the cluster itself cannot start; preserve it and recover from a verified backup.
Before repairing a running cluster, take a protected backup of its database and roles.

In the **db container's private console**, open an administrative session:
`psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres`. Inspect before making changes:

```sql
\getenv app_db POSTGRES_DB
\getenv app_user APP_DB_USER
SELECT datname, pg_get_userbyid(datdba) AS owner FROM pg_database WHERE datname = :'app_db';
SELECT rolname, rolcanlogin, rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = :'app_user';
```

For this new installation only, confirm that the requested names are dedicated to Gitea
(not a built-in database or an administrative role). If the role is missing, run
`CREATE ROLE :"app_user" LOGIN;`. Set its password privately with psql's `\password`
command followed by the actual application role name; enter the application password
from your password manager at the prompts. Do not paste passwords into SQL or logs.
If the database is missing, run `CREATE DATABASE :"app_db" OWNER :"app_user";`.
If it exists with the bootstrap administrator as owner, run
`ALTER DATABASE :"app_db" OWNER TO :"app_user";`. Do not repurpose an unrelated
role or database or grant superuser. A database containing existing application objects
needs a separate ownership/restore assessment; changing database owner does not transfer them.

Exit psql and confirm the db service becomes healthy before starting Gitea. Its probe
authenticates over the stack network as the application role and checks database
ownership plus USAGE and CREATE on the public schema. If still unhealthy, check the
role password and schema permissions instead of restarting repeatedly.

## Updates and backups

Before updating, stop Gitea writes and take a coordinated PostgreSQL logical backup and backup
of both Gitea volumes (data and config, including secrets). Store encrypted copies off-host.
Restore into an isolated stack and verify login, clone and push before updating production.
Keep the project name stable to retain the named volumes. Stay on PostgreSQL 18 for in-place
image updates; a major upgrade needs a separate database migration. Pin and test rootless
Gitea tags. If migrations have run, restore the matching database, data, config and image versions
rather than just downgrading the image. This single-host stack does not provide high availability.

References: [Rootless Gitea](https://docs.gitea.com/installation/install-with-docker-rootless/),
[configuration](https://docs.gitea.com/administration/config-cheat-sheet/),
[backup and restore](https://docs.gitea.com/administration/backup-and-restore/),
[PostgreSQL image](https://github.com/docker-library/docs/tree/master/postgres).

## Local smoke test (no Portainer)

With the default images already cached on a local Linux Docker engine and Compose
2.24.4 or newer, run `python3 scripts/smoke_gitea_postgres.py` from the repository
root. On Docker Desktop, pass `--socket "$HOME/.docker/run/docker.sock"` if needed.
The test gives the entire Compose startup 120 seconds, including creation and the
wait for PostgreSQL and Gitea to become healthy. On timeout it stops the startup
command and removes the project; cleanup time is separate. On success it reads the SSH banner on Gitea port 22 from the database container. It uses
private networks, no published ports and memory-backed data, and removes its project
on exit. The SSH probe has a 10-second client deadline and cleanup has a separate
20-second deadline. SIGTERM or Ctrl-C cancels startup or the probe and still attempts
cleanup. If Docker cannot confirm removal, the runner exits unsuccessfully and reports
the disposable project name; check its resources after the daemon recovers. It does
not test persistent storage, Traefik, or Git authentication.

Database health output distinguishes a non-owner from missing USAGE or CREATE on
the public schema. Connection, authentication and SQL errors share a generic message;
the probe never prints the login parameters or raw database errors.
