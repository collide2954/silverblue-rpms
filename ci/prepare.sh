#!/usr/bin/env bash
# Build the container images before a job needs them: ci/prepare.sh CONTAINERFILE...
# Each try can get another mirror of Fedora, so a slow mirror costs three minutes and not the whole job.
set -euo pipefail

for file; do
  for try in 1 2 3 4; do
    if timeout 180 podman build --quiet - <"$file"; then continue 2; fi
    echo "==> Try $try for $file failed"
  done
  exit 1
done
