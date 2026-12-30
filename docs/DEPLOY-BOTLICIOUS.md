# Deploying the Elmcreek bot to botlicious (k3s)

The image is built on the Pi and imported into k3s. No registry is used.
Requires git and either Docker or Podman on the Pi. Records are kept in PostgreSQL on a `local-path` volume.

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

# Database password: generated, never shown or committed
openssl rand -hex 24 | tr -d '\n' | sudo k3s kubectl -n discord-bots create secret generic elmcreek-db \
  --from-file=password=/dev/stdin
sudo k3s kubectl apply -f deploy/k8s/20-postgres.yaml -f deploy/k8s/40-backup.yaml
sudo k3s kubectl -n discord-bots rollout status statefulset/elmcreek-postgres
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

## Upgrading from the version without a database

```bash
git pull
bash deploy/k3s/build-and-import.sh
openssl rand -hex 24 | tr -d '\n' | sudo k3s kubectl -n discord-bots create secret generic elmcreek-db \
  --from-file=password=/dev/stdin
sudo k3s kubectl apply -f deploy/k8s/20-postgres.yaml -f deploy/k8s/30-deployment.yaml -f deploy/k8s/40-backup.yaml
sudo k3s kubectl -n discord-bots rollout restart deploy/elmcreek-bot
sudo k3s kubectl -n discord-bots rollout status deploy/elmcreek-bot
```

Keep the `elmcreek-db` secret. The database sets its password on first start, so
a new secret won't match an existing volume.

## Backups and restore

A CronJob writes a dump each day and keeps 14. They are **on the Pi's own
storage**, so copy them elsewhere to survive a failed SD card or SSD.

```bash
# back up now
sudo k3s kubectl -n discord-bots create job --from=cronjob/elmcreek-backup backup-now
# find the folder holding the dumps
sudo ls /var/lib/rancher/k3s/storage/*discord-bots_elmcreek-backups
# restore one (replaces the current data; stop the bot first)
sudo k3s kubectl -n discord-bots scale deploy/elmcreek-bot --replicas=0
sudo cat /var/lib/rancher/k3s/storage/*discord-bots_elmcreek-backups/FILE.dump |
  sudo k3s kubectl -n discord-bots exec -i elmcreek-postgres-0 -- \
  pg_restore -U elmcreek -d elmcreek --clean --if-exists --single-transaction
sudo k3s kubectl -n discord-bots scale deploy/elmcreek-bot --replicas=1
```
