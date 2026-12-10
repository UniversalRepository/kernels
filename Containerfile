FROM ghcr.io/void-linux/void-glibc-full:latest AS ukern-void-glibc

RUN xbps-install -Syu xbps && xbps-install -Syu && \
    xbps-install -y base-devel bash bc ccache clang23 lld23 llvm23 curl \
    ca-certificates elfutils-devel openssl-devel pahole python3 rsync cpio \
    kmod zstd xz git flex bison perl && xbps-remove -Oy

WORKDIR /repo
