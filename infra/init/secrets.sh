#!/bin/sh
# Create local passwords once. Existing files are never replaced, because the
# databases were set up with them.
set -eu
umask 077
dir=${1:-/secrets}
mkdir -p "$dir"
make_secret() {
  [ -s "$dir/$1" ] && return 0
  head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$dir/$1.tmp"
  mv "$dir/$1.tmp" "$dir/$1"
}
for name in postgres_owner postgres_app qdrant_key s3_access s3_secret models_token token_signing object_master_key; do
  make_secret "$name"
done
cat > "$dir/s3.json" <<JSON
{"identities":[{"name":"assay","credentials":[{"accessKey":"$(cat "$dir/s3_access")","secretKey":"$(cat "$dir/s3_secret")"}],"actions":["Admin","Read","Write","List","Tagging"]}]}
JSON
# Each container runs as its own user, so the files must be readable inside the
# volume. The host folder itself stays private to you.
chmod 0644 "$dir"/*
chmod 0711 "$dir"
