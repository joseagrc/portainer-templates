#!/bin/bash
# Rootless, single-replica startup. Never trace or print configuration values.
set +x
set -euo pipefail
umask 077
fail() { printf '%s\n' "$1" >&2; exit 1; }

declare -A overrides=() protected=()
for n in ${!GITEA__@}; do protected["${n,,}"]=1; done
for n in ${!OPT__@}; do
    [[ -n ${!n} ]] || continue
    key=GITEA__${n#OPT__}
    [[ ! -v protected[${key,,}] ]] || fail "Optional setting duplicates a stack-managed key"
    overrides["$key"]=${!n}
done
# Additional named settings: ampersand-separated section::key=value.
# Values support %26 (&) and %25 (%); no eval, shell expansion or sourcing.
extra=${GITEA_EXTRA_OPTIONS:-}
while [[ -n $extra ]]; do
    pair=${extra%%&*}
    if [[ $extra == *'&'* ]]; then extra=${extra#*&}; else extra=; fi
    [[ $pair =~ ^([a-zA-Z0-9_.-]+)::([a-zA-Z0-9_.-]+)=(.*)$ ]] || fail 'Invalid additional setting; expected section::key=value'
    section=${BASH_REMATCH[1],,}; key=${BASH_REMATCH[2]}; value=${BASH_REMATCH[3]}
    [[ -n $value ]] || continue
    [[ $section != *'__'* && $key != *'__'* && ! $section$key =~ _0[xX] ]] || fail 'Invalid setting name'
    [[ $section != default ]] || section=
    section=${section//./_0X2E_}; section=${section//-/_0X2D_}
    key=${key//./_0X2E_}; key=${key//-/_0X2D_}
    n=GITEA__${section}__${key}
    [[ ! -v protected[${n,,}] && ! -v overrides[$n] ]] || fail 'Additional setting duplicates a configured field or a stack-managed key'
    value=${value//%26/\&}; overrides[$n]=${value//%25/%}
done

conf=${GITEA_APP_INI:?}; dir=$(dirname "$conf"); old=
if [[ -L $conf ]]; then
    target=$(readlink "$conf")
    [[ $target =~ ^(\.portainer-opts\.[[:alnum:]]+)/live\.ini$ ]] || fail 'Refusing to replace an unmanaged app.ini symlink'
    old="$dir/${BASH_REMATCH[1]}"
    [[ -f $old/base.ini && -f $old/applied.ini && -f $old/live.ini ]] || fail 'Incomplete previous configuration; restore the config volume'
fi
if [[ -z $old && ${#overrides[@]} == 0 ]]; then
    exec /usr/local/bin/docker-entrypoint.sh "$@"
fi

next=$(mktemp -d "$dir/.portainer-opts.XXXXXXXX")
discard() { rm -f "$1"/{base.ini,applied.ini,live.ini,link}; rmdir "$1"; }
trap 'discard "$next"' EXIT
if [[ -n $old ]]; then
    # Revert only the previous overlay, retaining runtime-generated secrets and edits.
    # Overlapping edits are ambiguous. Stop without changing the live configuration.
    if cmp -s "$old/live.ini" "$old/applied.ini"; then
        cp "$old/base.ini" "$next/base.ini"
    elif size=$(wc -c < "$old/applied.ini") && head -c "$size" "$old/live.ini" | cmp -s - "$old/applied.ini"; then
        # A new terminal section can be adjacent to an overlay-only section.
        # Carry appended sections verbatim, but never rebind sectionless keys.
        offset=$((size + 1))
        tail -c "+$offset" "$old/live.ini" | awk 'NF && !seen { seen=1; valid=($0 ~ /^\[[^]]+\]$/) } END {exit !valid}' ||
            fail 'Conflicting app.ini append; the previous configuration is untouched'
        cat "$old/base.ini" > "$next/base.ini"
        tail -c "+$offset" "$old/live.ini" >> "$next/base.ini"
    else
        git merge-file -p "$old/live.ini" "$old/applied.ini" "$old/base.ini" > "$next/base.ini" ||
            fail 'Conflicting app.ini changes; the previous configuration is untouched. See the stack README.'
    fi
elif [[ -e $conf ]]; then
    cp "$conf" "$next/base.ini"
fi
GITEA_APP_INI="$next/base.ini" /usr/local/bin/docker-setup.sh
cp "$next/base.ini" "$next/applied.ini"
if (( ${#overrides[@]} )); then
    (
        for n in "${!overrides[@]}"; do export "$n=${overrides[$n]}"; done
        environment-to-ini --config "$next/applied.ini" >/dev/null 2>&1
    ) || fail 'Gitea rejected the configuration; values have not been logged'
fi
cp "$next/applied.ini" "$next/live.ini"
ln -s "${next##*/}/live.ini" "$next/link"
# Atomically publish the completed configuration on the same volume.
mv -Tf "$next/link" "$conf"
trap - EXIT
[[ -z $old ]] || discard "$old"
export GITEA_APP_INI="$next/live.ini"
if (( $# )); then exec "$@"; fi
exec /usr/local/bin/gitea -c "$GITEA_APP_INI" web
