configure_kernel() {
    local bore="/work/downloads/${bore_hash}.patch"
    fetch "$bore_url" "$bore_hash" "$bore"
    patch -d "$source" -p1 -F0 < "$bore"
    if [[ $cpu == znver5 ]] && ! grep -q '^config MZEN5$' "$source/arch/x86/Kconfig.cpu"; then
        patch -d "$source" -p1 -F0 < "$UKERN_ROOT/kernels/cachyos/znver5.patch"
    fi
    config --disable X86_NATIVE_CPU --disable MZEN4 --disable MZEN5
    case "$cpu" in
        generic|v2|v3|v4)
            local level=${cpu#v}
            [[ $cpu != generic ]] || level=1
            config --enable GENERIC_CPU --set-val X86_64_VERSION "$level"
            ;;
        znver4) config --disable GENERIC_CPU --enable MZEN4 ;;
        znver5) config --disable GENERIC_CPU --enable MZEN5 ;;
        *) die "unsupported CachyOS CPU: $cpu" ;;
    esac
    config --enable CACHY --enable SCHED_BORE \
        --disable SCHED_ALT --disable PREEMPT_RT --enable PREEMPT --disable PREEMPT_LAZY \
        --disable LTO_NONE --disable LTO_CLANG_FULL --enable LTO_CLANG_THIN \
        --disable CC_OPTIMIZE_FOR_PERFORMANCE --enable CC_OPTIMIZE_FOR_PERFORMANCE_O3 \
        --disable AUTOFDO_CLANG --disable PROPELLER_CLANG --disable RUST
}
