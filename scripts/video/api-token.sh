#!/usr/bin/env bash
# api-token.sh <token-url> <email> <password>
# Prints the token a JSON login endpoint answers (access_token, token or key), for seeding.
set -euo pipefail
curl -s -X POST "$1" -H 'Content-Type: application/json' \
  -d "$(jq -n --arg e "$2" --arg p "$3" '{email:$e,password:$p}')" | jq -er '.access_token // .token // .key'
