FROM ghcr.io/void-linux/void-glibc-full:latest AS ukern-void-glibc

RUN xbps-install -Syu xbps && xbps-install -Syu && \
    xbps-install -y base-devel bash bc ccache clang23 lld23 llvm23 curl \
    ca-certificates elfutils-devel openssl-devel pahole python3 rsync cpio \
    kmod zstd xz git flex bison perl && xbps-remove -Oy

WORKDIR /repo

FROM ghcr.io/void-linux/void-musl-full:latest AS ukern-void-musl

RUN xbps-install -Syu xbps && xbps-install -Syu && \
    xbps-install -y base-devel bash bc ccache clang23 lld23 llvm23 curl \
    ca-certificates elfutils-devel openssl-devel pahole python3 rsync cpio \
    kmod zstd xz git flex bison perl && xbps-remove -Oy

WORKDIR /repo

FROM docker.io/library/alpine:edge AS ukern-alpine

RUN apk upgrade --no-cache && apk add --no-cache \
    build-base bash bc ccache clang23 lld23 llvm23 curl ca-certificates \
    elfutils-dev openssl-dev pahole python3 rsync cpio kmod zstd xz git \
    flex bison perl coreutils findutils diffutils patch tar gzip sed grep linux-headers

WORKDIR /repo

FROM docker.io/chimeralinux/chimera:latest AS ukern-chimera

RUN apk upgrade --no-cache && apk add --no-cache \
    base-kernel-devel musl-devel llvm-clang llvm bc-gh ccache curl \
    ca-certificates git rsync libarchive-progs chimerautils-extra && \
    mkdir -p /usr/local/bin && \
    for tool in make sed tar; do ln -s "/usr/bin/g$tool" "/usr/local/bin/$tool"; done

ENV PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
WORKDIR /repo

FROM docker.io/library/archlinux:base AS ukern-arch

RUN pacman -Syu --noconfirm --needed base-devel bc ccache clang lld llvm \
    curl ca-certificates elfutils openssl pahole python rsync cpio kmod \
    zstd xz git && pacman -Scc --noconfirm

WORKDIR /repo
