#!/usr/bin/env bash
# Example seed (a notebook-sharing PR): imports two notebooks for demo@ through the public API,
# waiting for each job. Seeding goes through the REST API, never the database.
set -euo pipefail
API=http://localhost:8000/api
J=$("$H0/scripts/video/api-token.sh" $API/user/token-auth/ demo@example.test 'test123!')
create() { # $1 folder, $2 name, $3 description, $4 tag
  local job st
  job=$(curl -s -X POST $API/jobs/ -H "Authorization: JWT $J" -H 'Content-Type: application/json' \
    -d "{\"type\":\"import_notebook\",\"folder_id\":$1,\"name\":\"$2\",\"description\":\"$3\",\"tag_ids\":[$4]}" | jq -r .id)
  for _ in $(seq 1 90); do
    st=$(curl -s $API/jobs/$job/ -H "Authorization: JWT $J" | jq -r .state)
    [[ $st == finished || $st == failed || $st == cancelled ]] && break
    sleep 1
  done
  echo "$2: job $job $st"
}
create 12 "Reading list" "Books to read this year, with notes." 3
create 13 "Trip to Kraków" "Plans, bookings and a packing list." 5
