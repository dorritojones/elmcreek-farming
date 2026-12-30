# Deploying the Elmcreek bot to botlicious (k3s)

The image is built on the Pi and imported into k3s. No registry is used.
Requires git and either Docker or Podman on the Pi. The bot keeps no data, so there is no PVC.

## First deploy

```bash
git clone https://github.com/dorritojones/elmcreek-farming.git
cd elmcreek-farming
bash deploy/k3s/build-and-import.sh
sudo k3s kubectl apply -f deploy/k8s/00-namespace.yaml

# Token: typed at a hidden prompt, so it stays out of shell history
read -rsp "Bot token: " T; echo
printf '%s' "$T" | sudo k3s kubectl -n discord-bots create secret generic elmcreek-token \
  --from-file=DISCORD_BOT_TOKEN=/dev/stdin
unset T

sudo k3s kubectl apply -f deploy/k8s/30-deployment.yaml
sudo k3s kubectl -n discord-bots rollout status deploy/elmcreek-bot
sudo k3s kubectl -n discord-bots logs -f deploy/elmcreek-bot
```

A healthy start logs `Logged in as <bot>`.

## Updating

```bash
git pull
bash deploy/k3s/build-and-import.sh
sudo k3s kubectl apply -f deploy/k8s/30-deployment.yaml
sudo k3s kubectl -n discord-bots rollout restart deploy/elmcreek-bot
```
