#!/bin/sh
# Offline, disposable configuration process: no server, published port or stack.
set -eu
cd "$(dirname "$0")/.."
docker run --rm --pull never --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --tmpfs /etc/gitea:uid=1000,gid=1000 \
    --tmpfs /var/lib/gitea:uid=1000,gid=1000 --tmpfs /tmp \
    -v "$PWD/stacks/gitea-postgres/options/apply.sh:/apply.sh:ro" \
    --entrypoint /bin/bash docker.gitea.com/gitea:28.5.0-rootless -eu -o pipefail -c '
conf=$GITEA_APP_INI
test "$(id -u)" != 0
run() { /bin/bash /apply.sh /bin/true; }
export GITEA__security__INSTALL_LOCK=true OPT__mailer__ENABLED= OPT____APP_NAME=
run
grep -Eq "^APP_NAME *= *Gitea: Git with a cup of tea" "$conf"
! grep -q SMTP_PORT "$conf" || exit 1
export OPT__mailer__ENABLED=false OPT__mailer__SMTP_PORT=0 OPT____APP_NAME=Demo
export GITEA_EXTRA_OPTIONS="git.config::fetch.prune=true"
run
grep -Eq "^APP_NAME *= *Demo$" "$conf"
grep -Eq "^ENABLED *= *false$" "$conf"
grep -Eq "^SMTP_PORT *= *0$" "$conf"
grep -Fxq "[git.config]" "$conf"
grep -Eq "^fetch.prune *= *true$" "$conf"
printf "\n[local-test]\nTEST_VALUE = preserved\n" >> "$conf"
unset OPT__mailer__ENABLED OPT__mailer__SMTP_PORT OPT____APP_NAME GITEA_EXTRA_OPTIONS
run
grep -Eq "^APP_NAME *= *Gitea: Git with a cup of tea" "$conf"
grep -Eq "^TEST_VALUE *= *preserved$" "$conf"
! grep -q SMTP_PORT "$conf" || exit 1
# A missing specific quota inherits the global quota; explicit zero and -1 survive.
export OPT__repository__MAX_CREATION_LIMIT=10
for pair in : 3: :0 3:-1 :; do
    export OPT__repository__USER_MAX_CREATION_LIMIT=${pair%:*}
    export OPT__repository__ORG_MAX_CREATION_LIMIT=${pair#*:}
    run
    for key in MAX_CREATION_LIMIT USER_MAX_CREATION_LIMIT ORG_MAX_CREATION_LIMIT; do
        name=OPT__repository__${key}
        if [[ -n ${!name} ]]; then
            grep -Eq "^$key *= *${!name}$" "$conf"
        else
            ! grep -Eq "^$key *=" "$conf" || exit 1
        fi
    done
done
before=$(sha256sum "$conf")
export GITEA_EXTRA_OPTIONS="security::INSTALL_LOCK=false"
if run 2>/dev/null; then exit 1; fi
test "$before" = "$(sha256sum "$conf")"
unset GITEA_EXTRA_OPTIONS
export OPT__security__INSTALL_LOCK=false
target=$(readlink "$conf")
if run 2>/dev/null; then echo "Expected protected OPT__ input to be rejected" >&2; exit 1; fi
test "$before" = "$(sha256sum "$conf")"
test "$target" = "$(readlink "$conf")"
'
