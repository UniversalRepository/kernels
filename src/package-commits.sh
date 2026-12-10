#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail

checkout=$1 updates=$2
fail() { printf 'ukern: %s\n' "$*" >&2; exit 1; }
[[ -f $updates ]] || fail "missing update report: $updates"
git -C "$checkout" diff --cached --quiet || fail 'packages checkout has staged changes'
messages=()
while IFS=$'\t' read -r distro package version recipe; do
    [[ $distro =~ ^[a-z0-9-]+$ && $package =~ ^[a-zA-Z0-9+_.-]+$ && $version =~ ^[a-zA-Z0-9+_.-]+$ ]] || fail 'invalid package update metadata'
    [[ $recipe == "$distro/"* && $recipe != *..* && -d $checkout/$recipe && ! -L $checkout/$recipe ]] || fail "invalid recipe path: $recipe"
    git -C "$checkout" add -- "$recipe"
    if git -C "$checkout" diff --cached --quiet; then continue; fi
    message="$distro/$package: update to $version"
    git -C "$checkout" -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
        commit -m "$message"
    messages+=("$message")
done < <(LC_ALL=C sort -u "$updates")
[[ ${#messages[@]} -gt 0 ]] || exit 0
title=${messages[0]}
for message in "${messages[@]:1}"; do title+="; $message"; done
if (( ${#title} > 256 )); then title="${messages[0]} (+$((${#messages[@]} - 1)) more)"; fi
if [[ -n ${GITHUB_OUTPUT:-} ]]; then
    {
        printf 'title=%s\nupdates<<UPDATES\n' "$title"
        printf -- '- %s\n' "${messages[@]}"
        printf 'UPDATES\n'
    } >> "$GITHUB_OUTPUT"
fi
