#!/usr/bin/env bash
# Run on botlicious:  bash deploy.sh [namespace]
# RESET_TOKEN=1 bash deploy.sh   replaces the stored bot token.
set -euo pipefail
cd "$(dirname "$0")"
NS="${1:-botlicious}"
k() { sudo k3s kubectl -n "$NS" "$@"; }
sudo -v

if command -v docker >/dev/null; then
  builder=(sudo docker)
else
  command -v podman >/dev/null || { sudo apt-get update; sudo apt-get install -y podman; }
  builder=(sudo podman)
fi

IMAGE="localhost/elmcreek-bot:$(cat Dockerfile requirements.txt bot.py | sha256sum | cut -c1-12)"
"${builder[@]}" build -t "$IMAGE" .
"${builder[@]}" save "$IMAGE" | sudo k3s ctr images import -

sudo k3s kubectl create namespace "$NS" --dry-run=client -o yaml | sudo k3s kubectl apply -f -

new_token=
if [ "${RESET_TOKEN:-}" = 1 ] || ! k get secret elmcreek-bot >/dev/null 2>&1; then
  read -rsp "Discord bot token (hidden): " TOKEN; echo
  [ -n "$TOKEN" ] || { echo "No token entered."; exit 1; }
  printf '%s' "$TOKEN" |
    k create secret generic elmcreek-bot --from-file=DISCORD_BOT_TOKEN=/dev/stdin --dry-run=client -o yaml |
    k apply -f -
  unset TOKEN
  new_token=1
fi

sed "s|image: IMAGE|image: $IMAGE|" k8s.yaml | k apply -f -
[ -z "$new_token" ] || k rollout restart deployment/elmcreek-bot
k rollout status deployment/elmcreek-bot --timeout=180s

for _ in $(seq 30); do
  if k logs deployment/elmcreek-bot 2>/dev/null | grep -q "Logged in as"; then
    echo "OK: the bot is logged in to Discord."
    exit 0
  fi
  sleep 2
done
echo "FAILED: the bot did not log in. Recent logs:"
k logs deployment/elmcreek-bot --tail=30 || true
exit 1
