#!/usr/bin/env bash
set -euo pipefail

version=${1:-v1.12.0}
destination=${2:-/usr/local/bin/kanata}
platform=${3:-linux}
if [[ $# -lt 3 && $OSTYPE == darwin* ]]; then platform=macos; fi
case $(uname -m) in
  x86_64|amd64) arch=x64 ;;
  arm64|aarch64) arch=arm64 ;;
  *) printf 'Unsupported CPU architecture.\n' >&2; exit 1 ;;
esac

for tool in gh unzip shasum; do
  command -v "$tool" >/dev/null || { printf 'Missing dependency: %s\n' "$tool" >&2; exit 1; }
done

if [[ -x $destination ]] && [[ $("$destination" --version) == "kanata ${version#v}" ]]; then
  printf '%s already installed at %s\n' "$version" "$destination"
  exit 0
fi

asset="$platform-binaries-$arch.zip"
binary="kanata_${platform}_${arch}"
tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/kanata-install.XXXXXXXX")
trap 'rm -rf "$tmpdir"' EXIT
# Let GitHub report missing assets instead of hard-coding release availability.
gh release download "$version" --repo jtroo/kanata \
  --pattern "$asset" --pattern sha256sums --dir "$tmpdir"

checksum=$(awk -v asset="$asset" '$2 == asset { print $1 }' "$tmpdir/sha256sums")
[[ $checksum =~ ^[[:xdigit:]]{64}$ ]] || { printf 'Missing or invalid checksum for %s\n' "$asset" >&2; exit 1; }
printf '%s  %s\n' "$checksum" "$tmpdir/$asset" | shasum -a 256 -c -
# Extract only the non-cmd binary: config and TCP clients cannot run shell commands.
unzip -q "$tmpdir/$asset" "$binary" -d "$tmpdir"
chmod 755 "$tmpdir/$binary"
[[ $("$tmpdir/$binary" --version) == "kanata ${version#v}" ]] || { printf 'Downloaded binary version mismatch.\n' >&2; exit 1; }

directory=${destination%/*}
if mkdir -p "$directory" 2>/dev/null && [[ -w $directory ]]; then
  install -m 755 "$tmpdir/$binary" "$destination"
else
  sudo install -d "$directory"
  sudo install -m 755 "$tmpdir/$binary" "$destination"
fi
