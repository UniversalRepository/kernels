configure_kernel() {
    [[ $cpu == generic ]] || die "unsupported Zen CPU: $cpu"
    config --enable ZEN_INTERACTIVE --disable X86_NATIVE_CPU --disable RUST
}
