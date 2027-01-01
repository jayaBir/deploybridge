#!/usr/bin/env bash
# Offline delivery checks. This script cannot publish.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
rev=$(git rev-parse HEAD)
epoch=$(git show -s --format=%ct "$rev")
image="deploybridge-release:$rev"
archive=$(mktemp)
builder=$(docker buildx create --driver docker-container --driver-opt image=moby/buildkit:v0.26.2@sha256:de10faf919fc71ba4eb1dd7bd6449566d012b0c9436b1c61bfee21d621b009aa)
trap 'rm -f "$archive"; docker buildx rm "$builder"' EXIT
build() {
  docker buildx build --builder "$builder" --platform linux/amd64 --no-cache --provenance=false \
    --build-arg "SOURCE_DATE_EPOCH=$epoch" --build-arg "REVISION=$rev" \
    --output "type=docker,rewrite-timestamp=true,dest=$archive" -f Dockerfile.release -t "$image" .
  docker load -i "$archive"
}
build
first=$(docker image inspect "$image" --format '{{.Id}}')
build
second=$(docker image inspect "$image" --format '{{.Id}}')
echo "Rebuild IDs $first $second"
test "$first" = "$second"
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
 --entrypoint python "$image" -c '
import os, pathlib, importlib.util, ssl
import deploybridge.cloud, deploybridge.api, deploybridge.worker
from alembic.config import Config
from alembic.script import ScriptDirectory
assert os.getuid()==10001
assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()=="0010"
assert "Regional duty desk" in pathlib.Path("deploybridge/dashboard.html").read_text()
assert not any(pathlib.Path(p).exists() for p in ["tests","scripts",".env",".git","infra"])
assert importlib.util.find_spec("pytest") is None
assert ssl.create_default_context(cafile="/app/rds.pem").get_ca_certs()
'
