die() { printf 'ukern: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "required command: $1"; }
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
