#!/usr/bin/env bash
# Everyday update: pull the repo and deploy.   ~/home-av/spotipi/update.sh
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
git -C "$REPO" pull --ff-only
sudo "$REPO/deploy.sh"
