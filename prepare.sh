#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")" && pwd)"
base=aebe93a7db39ecfec01af40ba269b8456b733d94
reference=b566bc2b86de89cd932e765e49beff3617256005
image=ros@sha256:a18afd4a42ad603579d03b9012385dfeaf2e848423f0a6c41699766e7849c86c
work="$(mktemp -d /tmp/s10-sdk-repro.XXXXXX)"
echo "Workspace: $work"

if [[ "$#" -gt 1 ]]; then
  echo "Usage: bash prepare.sh [local-sdk-deploy-repository]" >&2
  exit 2
fi

if [[ "$#" -eq 1 ]]; then
  upstream="$(cd "$1" && pwd)"
else
  upstream="$work/upstream"
  git init -q "$upstream"
  git -C "$upstream" remote add origin https://github.com/DeepRoboticsLab/sdk_deploy.git
  git -C "$upstream" fetch --no-tags --depth=1 origin "$base" "$reference"
fi

export_source() {
  local ref="$1" destination="$2"
  git -C "$upstream" cat-file -e "$ref^{commit}"
  mkdir -p "$destination"
  git -C "$upstream" archive "$ref" src/drdds src/S10_sdk_deploy | tar -xf - -C "$destination"
}

export_source "$base" "$work/baseline-tree"
export_source "$reference" "$work/ref19-tree"
cp -a "$work/ref19-tree" "$work/s10-c-tree"
git -C "$work/s10-c-tree" apply --check "$root/s10-c-profile.patch"
git -C "$work/s10-c-tree" apply "$root/s10-c-profile.patch"
cp "$root/benchmark.py" "$root/increment.json" "$work/"

if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker pull --platform linux/arm64 "$image"
fi

docker run --rm --pull never --platform linux/arm64 --network none --cpus 4 \
  --mount "type=bind,source=$work,target=/work" \
  --entrypoint bash "$image" \
  -ec 'source /opt/ros/humble/setup.bash; exec python3 /work/benchmark.py'

echo "Results: $work/s10-profile-result.json"

