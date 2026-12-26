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
# The public half of the signing key, for services that only check tokens. It is derived, so
# installs that already have `token_signing` get it too, and it can't drift from the seed.
# The seed goes through a pipe, never into a command line or another file.
{
  # A PKCS#8 Ed25519 private key is this fixed header followed by the 32-byte seed.
  hex=302e020100300506032b657004220420$(cat "$dir/token_signing")
  while [ -n "$hex" ]; do
    rest=${hex#??}
    printf "\\$(printf '%03o' "0x${hex%"$rest"}")"
    hex=$rest
  done
} | openssl pkey -inform DER -pubout -outform DER | tail -c 32 | od -An -tx1 | tr -d ' \n' > "$dir/token_public.tmp"
# A pipeline hides its earlier failures, so check what came out.
[ "$(wc -c < "$dir/token_public.tmp")" -eq 64 ] || { echo "Could not derive token_public." >&2; exit 1; }
mv "$dir/token_public.tmp" "$dir/token_public"
cat > "$dir/s3.json" <<JSON
{"identities":[{"name":"pelorant","credentials":[{"accessKey":"$(cat "$dir/s3_access")","secretKey":"$(cat "$dir/s3_secret")"}],"actions":["Admin","Read","Write","List","Tagging"]}]}
JSON
# Each container runs as its own user, so the files must be readable inside the
# volume. The host folder itself stays private to you.
# The gateway mounts only this folder, so it holds only what the gateway needs. A folder, not
# single files: on a first run containers are created before these files exist.
mkdir -p "$dir/gateway"
for name in postgres_app qdrant_key s3_access s3_secret object_master_key models_token token_public; do
  cp "$dir/$name" "$dir/gateway/$name"
done
# The worker that runs evals asks questions as the person who started the run, so it alone also
# gets the signing key. The worker that reads uploaded files never does.
mkdir -p "$dir/evaluator"
for name in postgres_app qdrant_key s3_access s3_secret object_master_key models_token token_signing; do
  cp "$dir/$name" "$dir/evaluator/$name"
done
find "$dir" -type f -exec chmod 0644 {} +
chmod 0711 "$dir" "$dir/gateway" "$dir/evaluator"
