# URepo kernels

Building various customized Linux kernels for URepo

## Building

Dependencies:
- Bash
- Python >=3.11
- Git
- Podman

```sh
./ukern list
./ukern build "$DISTRO/$KERNEL"
```

Build output is stored in `output/`.

## Container images

Images are defined in `Containerfile`, stages named `ukern-*` are published by CI.

To build one locally:

```sh
podman build -f Containerfile --target "$IMAGE" -t "$IMAGE" .
UKERN_IMAGE="$IMAGE" ./ukern build "$DISTRO/$KERNEL"
```

# Releases

To prepare package templates, download the release archives, manifests, and `plan.json` into one directory:

```sh
./ukern update-packages /path/to/release /path/to/packages RELEASE_TAG
```

Changes are left uncommitted.

## Configuration

Build targets are defined in `targets.toml`. Kernel versions, sources, and checksums are defined in `kernels/*/kernel.toml`.
