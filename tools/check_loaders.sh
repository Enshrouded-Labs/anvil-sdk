#!/usr/bin/env bash
# Run from Anvil's root. The input checkouts stay untouched.
set -euo pipefail
if (( $# != 3 )); then
    echo "usage: bash tools/check_loaders.sh KILN SHROUDFORGE OUTPUT_DIRECTORY" >&2
    exit 2
fi
kiln=$1
sf=$2
out=$3
python=${PYTHON:-python3}
export PYTHONDONTWRITEBYTECODE=1
revision=$(git rev-parse HEAD)
timestamp=$(git log -1 --format=%ct)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

"$python" tools/check_sigdb.py
"$python" tools/test_check_shroudforge.py
"$python" tools/test_export_shroudforge.py "$sf"
"$python" tools/test_export_kiln.py "$kiln"
"$python" tools/export_shroudforge.py "$sf" "$tmp/shroudforge-profiles.zip"
"$python" tools/export_kiln.py "$kiln" "$tmp/kiln-import.zip" \
    --revision "$revision" --timestamp "$timestamp"

# Compile the adapter as an example of the real crate with its own lockfile.
# Limit the copy to workspace sources and the files embedded by kiln-manage.
src=$tmp/kiln
mkdir "$src"
tar -C "$kiln" --exclude=target -cf - Cargo.toml Cargo.lock VERSION crates \
    launcher/src-tauri launcher/src/data managed/services/Kiln.Visuals/Data \
    runner/kilnctl schema native/core/gates tools/vscode/scripts \
    agent/skills/kiln-modding/references | tar -C "$src" -xf -
mkdir -p "$src/crates/kiln-manage/examples"
cp tools/consumers/kiln.rs "$src/crates/kiln-manage/examples/anvil_check.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-"$tmp/target"}
export CARGO_PROFILE_DEV_DEBUG=0
cargo build --manifest-path "$src/Cargo.toml" --locked \
    --package kiln-manage --features zip --example anvil_check

native="$sf/modules/game-runtime/native"
"${CXX:-g++}" -std=c++20 -I"$native" "$native/loaded-resources/select_resource_profile.cpp" \
    tools/consumers/shroudforge.cpp -o "$tmp/shroudforge-check"
readers=("$CARGO_TARGET_DIR/debug/examples/anvil_check" "$tmp/shroudforge-check")
"$python" tools/test_verify_consumers.py "$kiln" "$sf" "${readers[@]}"
"$python" tools/verify_consumers.py "$tmp/kiln-import.zip" "$tmp/shroudforge-profiles.zip" \
    "${readers[@]}" --report "$tmp/loader-report.md"
mkdir -p "$out"
mv "$tmp/kiln-import.zip" "$tmp/shroudforge-profiles.zip" "$tmp/loader-report.md" "$out/"
