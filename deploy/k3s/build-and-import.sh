#!/usr/bin/env bash
# Run on botlicious, from a clone of this repo. Builds the image natively
# (arm64) and imports it into k3s's containerd. No registry involved.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE_TAG="elmcreek-bot:local"

echo "==> Building $IMAGE_TAG"
sudo docker build -t "$IMAGE_TAG" "$REPO_ROOT"

echo "==> Importing into k3s's containerd (namespace k8s.io)"
sudo docker save "$IMAGE_TAG" | sudo k3s ctr -n k8s.io images import -

echo "==> Done. On an already-running Deployment:"
echo "    sudo k3s kubectl -n elmcreek rollout restart deploy/elmcreek-bot"
