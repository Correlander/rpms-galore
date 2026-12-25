#!/usr/bin/env bash
# Add a new signing subkey and update GitHub. Needs your offline key directory.
#   rotate_subkey.sh KEYDIR                 routine renewal before expiry
#   rotate_subkey.sh KEYDIR --compromised   after revoking the old subkey (see docs/operations.md)
set -euo pipefail
keydir=$(realpath "${1:?usage: rotate_subkey.sh KEYDIR [--compromised]}")
mode=${2:-}
[ -z "$mode" ] || [ "$mode" = --compromised ] || { echo "unknown option $mode" >&2; exit 1; }
cd "$(dirname "$0")/.."
# shellcheck source=scripts/keys.sh
source scripts/keys.sh
toml() { python3 -c 'import sys,tomllib;print(tomllib.load(open("config/repo.toml","rb"))[sys.argv[1]])' "$1"; }
read -rsp "Key passphrase: " KEY_PASSPHRASE; echo; export KEY_PASSPHRASE
home="$keydir/gnupg"
fpr=$(primary_fingerprint "$home")
[ -n "$fpr" ] || { echo "no secret key in $home" >&2; exit 1; }
[ "$fpr" = "$(toml key_fingerprint)" ] || { echo "this is not this repository's key" >&2; exit 1; }
if [ "$mode" = --compromised ] && [ -n "$(newest_subkey "$home")" ]; then
  echo "revoke the leaked subkey first: see docs/operations.md" >&2; exit 1
fi
_gpg "$home" --quick-add-key "$fpr" rsa4096 sign 2y
export_keys "$keydir"
cp "$keydir/repo.asc" keys/repo.asc
chmod 644 keys/repo.asc
gh secret set GPG_SIGNING_KEY --env release < "$keydir/ci-subkey.asc"
printf %s "$KEY_PASSPHRASE" | gh secret set GPG_PASSPHRASE --env release
rm -f "$keydir/ci-subkey.asc"
if [ "$mode" = --compromised ]; then
  python3 scripts/configure.py int config/repo.toml signing_epoch $(($(toml signing_epoch) + 1))
fi
git add keys/repo.asc config/repo.toml
git commit -m "Rotate signing subkey"
git push origin main
echo "Tell clients to re-import the key: see docs/operations.md"
