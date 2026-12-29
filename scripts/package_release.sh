#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BINARY="$ROOT/build-release/cppapplab"
OUTPUT="$ROOT/dist"
if [[ $# -ge 1 && -n "$1" ]]; then BINARY="$1"; fi
if [[ $# -ge 2 && -n "$2" ]]; then OUTPUT="$2"; fi

if [[ "$BINARY" != /* ]]; then BINARY="$ROOT/$BINARY"; fi
if [[ "$OUTPUT" != /* ]]; then OUTPUT="$ROOT/$OUTPUT"; fi

if [[ ! -x "$BINARY" ]]; then
    echo "[FAIL] Release binary is missing or not executable: $BINARY" >&2
    exit 2
fi
if ! git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "[FAIL] Package creation requires a Git checkout." >&2
    exit 2
fi

PROJECT_VERSION="$(awk '$1 == "VERSION" { print $2; exit }' "$ROOT/CMakeLists.txt")"
if [[ ! -r /etc/os-release ]]; then
    echo "[FAIL] Cannot identify the learner-package build target." >&2
    exit 2
fi
# shellcheck disable=SC1091
source /etc/os-release
TARGET_UBUNTU_VERSION="${CPPAPPLAB_PACKAGE_UBUNTU_VERSION:-${VERSION_ID:-}}"
case "$TARGET_UBUNTU_VERSION" in
    22.04|24.04) ;;
    *)
        echo "[FAIL] Learner packages support Ubuntu 22.04 and 24.04; requested $TARGET_UBUNTU_VERSION." >&2
        exit 2
        ;;
esac
if [[ "$ID" != "ubuntu" || "$VERSION_ID" != "$TARGET_UBUNTU_VERSION" || "$(uname -m)" != x86_64 ]]; then
    echo "[FAIL] Package target $TARGET_UBUNTU_VERSION does not match build host ${PRETTY_NAME:-unknown}." >&2
    exit 2
fi
TARGET_UBUNTU_SLUG="ubuntu$TARGET_UBUNTU_VERSION"
TARGET_UBUNTU_LABEL="Ubuntu $TARGET_UBUNTU_VERSION LTS x86_64"
COMMIT="$(git -C "$ROOT" rev-parse HEAD)"
SHORT_SHA="$(printf '%s' "$COMMIT" | cut -c1-12)"
SOURCE_DATE_EPOCH="$(git -C "$ROOT" log -1 --format=%ct HEAD)"
if [[ -z "$PROJECT_VERSION" || -z "$COMMIT" ]]; then
    echo "[FAIL] Cannot determine the package version or source commit." >&2
    exit 2
fi

mkdir -p "$OUTPUT"
OUTPUT="$(cd "$OUTPUT" && pwd)"
TEMP_ROOT="$(mktemp -d)"
trap 'rm -rf "$TEMP_ROOT"' EXIT

SOURCE_NAME="CppAppLab-source-v$PROJECT_VERSION-$SHORT_SHA"
LEARNER_NAME="CppAppLab-learner-$TARGET_UBUNTU_SLUG-x86_64-v$PROJECT_VERSION-$SHORT_SHA"
SOURCE_ARCHIVE="$OUTPUT/$SOURCE_NAME.tar.gz"
LEARNER_ARCHIVE="$OUTPUT/$LEARNER_NAME.tar.gz"

echo "[INFO] Creating source archive: $(basename "$SOURCE_ARCHIVE")"
git -C "$ROOT" archive --format=tar --prefix="$SOURCE_NAME/" HEAD | gzip -n > "$SOURCE_ARCHIVE"

LEARNER_ROOT="$TEMP_ROOT/$LEARNER_NAME"
mkdir -p "$LEARNER_ROOT/bin" "$LEARNER_ROOT/scripts" "$LEARNER_ROOT/docs"
install -m 0644 "$ROOT/LICENSE" "$LEARNER_ROOT/LICENSE"

install -m 0755 "$BINARY" "$LEARNER_ROOT/bin/cppapplab.bin"
cp -a "$ROOT/course" "$LEARNER_ROOT/course"
cp -a "$ROOT/labs" "$LEARNER_ROOT/labs"
# Fixed learner CMake acceptance helpers are part of the relocatable package.
cp -a "$ROOT/cmake" "$LEARNER_ROOT/cmake"
# Ship only runtime web assets and the existing loopback service, not tests/caches.
mkdir -p "$LEARNER_ROOT/web/server" "$LEARNER_ROOT/web/ui"
install -m 0644 "$ROOT"/web/server/*.py "$LEARNER_ROOT/web/server/"
install -m 0644 "$ROOT"/web/ui/* "$LEARNER_ROOT/web/ui/"
install -m 0755 "$ROOT/packaging/start-web-workbench.sh" "$LEARNER_ROOT/start-web-workbench"
sed "s/@TARGET_UBUNTU_VERSION@/$TARGET_UBUNTU_VERSION/g" \
    "$ROOT/packaging/prepare-ubuntu.sh" > "$LEARNER_ROOT/prepare-ubuntu"
chmod 0755 "$LEARNER_ROOT/prepare-ubuntu"
install -m 0644 "$ROOT/README.md" "$LEARNER_ROOT/README-REPOSITORY.md"
install -m 0644 "$ROOT/docs/QUICKSTART.md" "$LEARNER_ROOT/docs/QUICKSTART.md"
install -m 0644 "$ROOT/docs/ENVIRONMENT_WSL2_UBUNTU.md" "$LEARNER_ROOT/docs/ENVIRONMENT_WSL2_UBUNTU.md"
install -m 0755 "$ROOT/scripts/check_environment.sh" "$LEARNER_ROOT/scripts/check_environment.sh"
mkdir -p "$LEARNER_ROOT/scripts/lib"
install -m 0644 "$ROOT/scripts/lib/ubuntu-support.sh" "$LEARNER_ROOT/scripts/lib/ubuntu-support.sh"
sed "s/@TARGET_UBUNTU_VERSION@/$TARGET_UBUNTU_VERSION/g" \
    "$ROOT/packaging/LEARNER-README.md" > "$LEARNER_ROOT/README.md"

cat > "$LEARNER_ROOT/cppapplab" <<'WRAPPER'
#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
"$ROOT/prepare-ubuntu" --platform
export CPPAPPLAB_DATA_DIR="$ROOT"
export CPPAPPLAB_LAUNCH_COMMAND="$ROOT/cppapplab"
exec "$ROOT/bin/cppapplab.bin" "$@"
WRAPPER
chmod 0755 "$LEARNER_ROOT/cppapplab"

cat > "$LEARNER_ROOT/BUILD-INFO.txt" <<EOF
Project: CppAppLab
Version: $PROJECT_VERSION
Source commit: $COMMIT
Build target: $TARGET_UBUNTU_LABEL
Build configuration: Release, BUILD_TESTING=OFF
Package type: relocatable learner package (CLI and local browser workbench)
Reference baselines: included for platform-owned multi-stage acceptance fixtures
EOF

find "$LEARNER_ROOT" -type f -exec touch -d "@$SOURCE_DATE_EPOCH" {} +
find "$LEARNER_ROOT" -type d -exec touch -d "@$SOURCE_DATE_EPOCH" {} +

echo "[INFO] Creating learner archive: $(basename "$LEARNER_ARCHIVE")"
tar --sort=name \
    --mtime="@$SOURCE_DATE_EPOCH" \
    --owner=0 --group=0 --numeric-owner \
    -C "$TEMP_ROOT" -cf - "$LEARNER_NAME" | gzip -n > "$LEARNER_ARCHIVE"

SOURCE_SHA256="$(sha256sum "$SOURCE_ARCHIVE" | awk '{print $1}')"
LEARNER_SHA256="$(sha256sum "$LEARNER_ARCHIVE" | awk '{print $1}')"

cat > "$OUTPUT/package-manifest.json" <<EOF
{
  "schema_version": 1,
  "project": "CppAppLab",
  "version": "$PROJECT_VERSION",
  "source_commit": "$COMMIT",
  "target": "$TARGET_UBUNTU_LABEL",
  "packages": {
    "source": {
      "file": "$(basename "$SOURCE_ARCHIVE")",
      "sha256": "$SOURCE_SHA256"
    },
    "learner": {
      "file": "$(basename "$LEARNER_ARCHIVE")",
      "sha256": "$LEARNER_SHA256",
      "prebuilt_cli": true,
      "includes_web_workbench": true,
      "includes_course_fixtures": true,
      "includes_reference_baselines": true
    }
  }
}
EOF

(
    cd "$OUTPUT"
    sha256sum "$(basename "$SOURCE_ARCHIVE")" \
        "$(basename "$LEARNER_ARCHIVE")" \
        package-manifest.json > SHA256SUMS
)

echo "[PASS] Release packages created."
echo "  Source:  $SOURCE_ARCHIVE"
echo "  Learner: $LEARNER_ARCHIVE"
echo "  Manifest: $OUTPUT/package-manifest.json"
echo "  Checksums: $OUTPUT/SHA256SUMS"
