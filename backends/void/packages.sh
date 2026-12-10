#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail

checkout=$1 tag=$2
parent=$checkout/void/srcpkgs
[[ -d $parent ]] || { echo 'ukern: expected packages checkout with void/srcpkgs' >&2; exit 1; }
fail() { printf 'ukern: %s\n' "$*" >&2; exit 1; }
declare -A versions builds sums counts
while IFS=$'\t' read -r backend libc kernel cpu version build release checksum artifact; do
    [[ $backend == void && $libc == glibc ]] || fail "unsupported package backend: $backend/$libc"
    distro=$backend
    [[ ! ${versions[$kernel]+set} || ${versions[$kernel]} == "$version" && ${builds[$kernel]} == "$build" ]] || fail "inconsistent $kernel variants"
    versions[$kernel]=$version builds[$kernel]=$build
    sums[$kernel/$cpu]=$checksum
    counts[$kernel]=$(( ${counts[$kernel]:-0} + 1 ))
    expected=${version/+/-}
    [[ $cpu == generic ]] || expected+=-$cpu
    [[ $release == "${expected}_$build" ]] || fail "unexpected kernel release: $release"
    [[ $artifact == "ukern-void-$kernel-$cpu-glibc-${version}_$build.tar.zst" ]] || fail "unexpected archive: $artifact"
done
[[ ${#versions[@]} -gt 0 ]] || fail 'no manifests'
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for kernel in "${!versions[@]}"; do
    template=$parent/linux-$kernel/template
    [[ -f $template && ! -L ${template%/template} ]] || fail "missing source template: $template"
    for variable in version revision _release _build checksum; do
        [[ $(grep -c "^$variable=" "$template") == 1 ]] || fail "expected one $variable in $template"
    done
    old_version=$(sed -n 's/^version=//p' "$template")
    old_revision=$(sed -n 's/^revision=//p' "$template")
    [[ $old_revision =~ ^[0-9]+$ ]] || fail "invalid revision in $template"
    revision=1
    [[ $old_version != "${versions[$kernel]}" ]] || revision=$old_revision
    cpus=generic
    if [[ $kernel == cachyos ]]; then
        cpus=$(sed -n 's/^_cpus="\([a-z0-9 ]*\)"$/\1/p' "$template")
        [[ -n $cpus ]] || fail "missing CPU list in $template"
    fi
    checksums=()
    for cpu in $cpus; do
        [[ ${sums[$kernel/$cpu]+set} ]] || fail "missing $kernel/$cpu archive"
        checksums+=("${sums[$kernel/$cpu]}")
    done
    [[ ${#checksums[@]} == "${counts[$kernel]}" ]] || fail "CPU list differs from $kernel manifests"
    candidate=$work/$kernel
    skipping=false
    while IFS= read -r line || [[ -n $line ]]; do
        if $skipping; then
            [[ $line != *\"* ]] || skipping=false
            continue
        fi
        case $line in
            version=*) line="version=${versions[$kernel]}" ;;
            revision=*) line="revision=$revision" ;;
            _release=*) line="_release=\"$tag\"" ;;
            _build=*) line="_build=${builds[$kernel]}" ;;
            checksum=*)
                value=${line#checksum=}
                if [[ $value == \"* && ${value:1} != *\"* ]]; then skipping=true; fi
                printf 'checksum="\n'
                printf ' %s\n' "${checksums[@]}"
                printf '"\n'
                continue
                ;;
        esac
        if [[ $kernel == cachyos && $line == *'_kernver="${version%%+*}-ukern-void-$1_${_build}"'* ]]; then
            printf '\tlocal _cpu=${1/generic/}\n'
            line=$'\t''_kernver="${version/+/-}${_cpu:+-${_cpu}}_${_build}"'
        elif [[ $kernel == zen ]]; then
            line=${line//'-ukern-void-generic_${_build}'/'_${_build}'}
        fi
        printf '%s\n' "$line"
    done < "$template" > "$candidate"
    $skipping && fail "unterminated checksum in $template"
    if [[ $old_version == "${versions[$kernel]}" ]] && ! cmp -s "$template" "$candidate"; then
        sed -i "s/^revision=.*/revision=$((old_revision + 1))/" "$candidate"
    fi
    bash -n "$candidate"
done
for kernel in "${!versions[@]}"; do
    cmp -s "$work/$kernel" "$parent/linux-$kernel/template" && continue
    cat "$work/$kernel" > "$parent/linux-$kernel/template"
    if [[ -n ${UKERN_UPDATES_FILE:-} ]]; then
        printf '%s\t%s\t%s\t%s\n' "$distro" "linux-$kernel" "${versions[$kernel]}" \
            "$distro/srcpkgs/linux-$kernel" >> "$UKERN_UPDATES_FILE"
    fi
    printf 'Updated linux-%s\n' "$kernel"
done
