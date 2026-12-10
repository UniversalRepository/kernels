#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail

die() { printf 'ukern: %s\n' "$*" >&2; exit 1; }
fetch() {
    local url=$1 digest=$2 path=$3 algorithm=${4:-sha256}
    mkdir -p "$(dirname "$path")"
    if [[ ! -f $path ]]; then
        curl --fail --location --retry 3 "$url" --output "$path.part"
        mv "$path.part" "$path"
    fi
    if [[ $algorithm == b2 ]]; then
        printf '%s  %s\n' "$digest" "$path" | b2sum --check --status
    else
        printf '%s  %s\n' "$digest" "$path" | sha256sum --check --status
    fi || die "checksum mismatch: $path"
}

config() { "$source/scripts/config" --file "$output/.config" "$@"; }

require_config() {
    grep -qx -- "$1" "$output/.config" || die "kernel configuration missing: $1"
}

validate_config() {
    local config=$output/.config
    ! grep -qx 'CONFIG_X86_NATIVE_CPU=y' "$config" || die 'native CPU selection is enabled'
    if [[ $kernel == zen ]]; then
        require_config 'CONFIG_ZEN_INTERACTIVE=y'
    else
        require_config 'CONFIG_LTO_CLANG_THIN=y'
        require_config 'CONFIG_CACHY=y'
        require_config 'CONFIG_SCHED_BORE=y'
        if [[ $cpu == znver4 || $cpu == znver5 ]]; then
            require_config "CONFIG_MZEN${cpu#znver}=y"
            require_config '# CONFIG_GENERIC_CPU is not set'
        else
            local level=${cpu#v}
            [[ $cpu != generic ]] || level=1
            require_config 'CONFIG_GENERIC_CPU=y'
            require_config "CONFIG_X86_64_VERSION=$level"
        fi
    fi
}

stage_headers() {
    mkdir -p "$headers"
    rsync -a --prune-empty-dirs --include='*/' --include='Makefile*' --include='Kbuild*' \
        --include='Kconfig*' --include='*.h' --include='*.lds*' --include='*.tbl' \
        --include='*.bc' --exclude='*' "$source/" "$headers/"
    cp -a "$output/include/." "$headers/include/"
    cp -a "$output/arch/x86/include/." "$headers/arch/x86/include/"
    cp -a "$source/scripts/." "$headers/scripts/"
    cp -a "$output/scripts/." "$headers/scripts/"
    mkdir -p "$headers/arch/x86/kernel" "$headers/tools/objtool"
    cp "$output/arch/x86/kernel/asm-offsets.s" "$headers/arch/x86/kernel/"
    cp "$output/tools/objtool/objtool" "$headers/tools/objtool/"
    cp "$source/kernel/bounds.c" "$headers/kernel/"
    cp "$output/Module.symvers" "$headers/"
    cp "$output/.config" "$headers/"
    cp "$source/Makefile" "$headers/Makefile"
}

source "$UKERN_ROOT/kernels/$kernel/kernel.sh"
source "$UKERN_ROOT/backends/$backend/backend.sh"

backend_environment
source=/work/source output=/work/build stage=/work/stage
archive="/work/downloads/${source_hash}.tar.gz" config="/work/downloads/${config_hash}.config"
jobs=${UKERN_JOBS:-4}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || die 'UKERN_JOBS must be positive'
fetch "$source_url" "$source_hash" "$archive" "$source_hash_type"
fetch "$config_url" "$config_hash" "$config"
rm -rf "$source" "$output" "$stage"
mkdir -p "$source" "$output" "$stage"
tar -xf "$archive" --strip-components=1 -C "$source"
[[ -f $source/Makefile && -d $source/scripts ]] || die 'unexpected source archive layout'
cp "$config" "$output/.config"
configure_kernel
upstream_release=$(make -s -C "$source" kernelversion)
release_name=${version/+/-}
[[ $cpu == generic ]] || release_name+="-$cpu"
[[ $release_name == "$upstream_release"* ]] || die 'version differs from upstream kernel release'
config --disable LOCALVERSION_AUTO \
    --set-str LOCALVERSION "${release_name#"$upstream_release"}_${revision}" \
    --disable MODULE_COMPRESS_NONE --disable MODULE_COMPRESS_XZ \
    --disable MODULE_COMPRESS_GZIP --enable MODULE_COMPRESS_ZSTD --enable MODULE_COMPRESS_ALL \
    --enable MODULE_SIG --enable MODULE_SIG_ALL \
    --set-str SYSTEM_TRUSTED_KEYS '' --set-str SYSTEM_REVOCATION_KEYS ''
export CCACHE_DIR=/cache CCACHE_BASEDIR=/work CCACHE_COMPRESS=1
export KBUILD_BUILD_USER=ukern KBUILD_BUILD_HOST=UniversalRepository
export KBUILD_BUILD_TIMESTAMP
KBUILD_BUILD_TIMESTAMP=$(date -u -d "@${SOURCE_DATE_EPOCH:-0}")
export KCFLAGS="-ffile-prefix-map=/work=." LDFLAGS=
ccache --max-size "${CCACHE_MAXSIZE:-1G}"
ccache --zero-stats
flags=(-C "$source" O="$output" ARCH=x86_64 "CC=ccache $cc" "HOSTCC=ccache $cc")
[[ ! $llvm ]] || flags+=("LLVM=$llvm")
make "${flags[@]}" olddefconfig
validate_config
kernel_release=$(make -s "${flags[@]}" kernelrelease)
[[ $kernel_release == "${release_name}_${revision}" ]] || die "unexpected kernel release: $kernel_release"
make "${flags[@]}" -j"$jobs" bzImage modules
make "${flags[@]}" INSTALL_MOD_PATH="$stage" INSTALL_MOD_STRIP=1 DEPMOD=true modules_install
mkdir -p "$stage/usr/lib" "$stage/boot"
if [[ -d $stage/lib/modules ]]; then
    mv "$stage/lib/modules" "$stage/usr/lib/"
    rmdir "$stage/lib"
fi
install -m644 "$output/arch/x86/boot/bzImage" "$stage/boot/vmlinuz-$kernel_release"
install -m644 "$output/System.map" "$stage/boot/System.map-$kernel_release"
install -m644 "$output/.config" "$stage/boot/config-$kernel_release"
headers="$stage/usr/src/kernel-headers-$kernel_release"
stage_headers
modules="$stage/usr/lib/modules/$kernel_release"
rm -f "$modules/build" "$modules/source"
ln -s "../../../src/kernel-headers-$kernel_release" "$modules/build"
depmod -b "$stage/usr" -F "$output/System.map" "$kernel_release"
backend_validate
ccache --show-stats
artifact="ukern-$id-${version}_$revision.tar.zst"
tar --sort=name --mtime="@${SOURCE_DATE_EPOCH:-0}" --owner=0 --group=0 --numeric-owner \
    -C "$stage" -I 'zstd -T1 -6' -cf "/output/$artifact" boot usr
export kernel_release artifact
python3 "$UKERN_ROOT/src/ukern.py" manifest /output
