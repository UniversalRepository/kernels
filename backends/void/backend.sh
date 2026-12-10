backend_environment() {
    [[ $libc == glibc ]] || die 'Void musl builds are not configured yet'
    if [[ $compiler == llvm ]]; then
        llvm=/usr/lib/llvm/23/bin/
        cc=${llvm}clang
    else
        llvm=
        cc=gcc
    fi
}
backend_validate() {
    [[ -f $stage/boot/vmlinuz-$kernel_release ]] || die 'missing kernel image'
    [[ -s $headers/Module.symvers ]] || die 'missing module symbol versions'
    [[ -x $headers/tools/objtool/objtool ]] || die 'missing objtool'
    [[ -f $headers/include/generated/autoconf.h ]] || die 'missing generated configuration'
    [[ -L $stage/usr/lib/modules/$kernel_release/build ]] || die 'missing headers link'
}
