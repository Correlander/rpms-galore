#!/usr/bin/env bash
# One-time setup for your own copy of this template. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=scripts/keys.sh
source scripts/keys.sh
say() { printf '\n==> %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }
ask_yes() { local a; read -rp "$1 [y/N] " a; [[ $a == [yY]* ]]; }
toml() { python3 -c 'import sys,tomllib;print(tomllib.load(open(sys.argv[1],"rb"))[sys.argv[2]])' "$@"; }

say "Checking tools"
for t in gh gpg git python3 curl; do command -v "$t" >/dev/null || die "please install $t"; done
python3 -c 'import tomllib' 2>/dev/null || die "python 3.11 or newer is required"
gh auth status >/dev/null || die "run: gh auth login"
[ "$(git branch --show-current)" = main ] || die "run this on the main branch"

slug=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
owner=${slug%/*}; repo=${slug#*/}
[ "$(gh repo view --json visibility --jq .visibility)" = PUBLIC ] ||
  die "the repository must be public (free GitHub Pages and attestations depend on it)"
lower_owner=$(tr '[:upper:]' '[:lower:]' <<<"$owner")
base="https://$lower_owner.github.io/$repo"
[ "$(tr '[:upper:]' '[:lower:]' <<<"$repo")" = "$lower_owner.github.io" ] &&
  base="https://$lower_owner.github.io"

say "Repository: $slug  ->  $base"
if [ "$(toml config/repo.toml base_url)" != "$base" ]; then
  rm -f lock/*.json keys/repo.asc keys/vendor/*.asc   # never inherit another owner's state
fi

read -rp "Display name [My RPM remote]: " name; name=${name:-My RPM remote}
[[ $name =~ ^[A-Za-z0-9\ ._-]{5,80}$ ]] || die "use 5-80 letters, digits, spaces, dots, dashes"
read -rp "Short repo id (lower-case letters, digits, dashes) [my-remote]: " id; id=${id:-my-remote}
[[ $id =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "invalid id"
enabled=()
for f in packages/*.toml; do
  p=$(basename "$f" .toml)
  if ask_yes "Enable $p?"; then enabled+=("$p"); python3 scripts/configure.py bool "$f" enabled true
  else python3 scripts/configure.py bool "$f" enabled false; fi
done
[ ${#enabled[@]} -gt 0 ] || die "enable at least one package"

say "Signing key (generating can take a minute)"
keydir="$HOME/rpm-remote-keys/$owner-$repo"
read -rsp "Key passphrase (12+ characters): " KEY_PASSPHRASE; echo
[ ${#KEY_PASSPHRASE} -ge 12 ] || die "passphrase too short"
if [ ! -d "$keydir/gnupg" ]; then
  [ ! -f keys/repo.asc ] ||
    die "keys/repo.asc exists but $keydir/gnupg is missing. Restore it from your offline copy."
  read -rsp "Repeat passphrase: " again; echo
  [ "$again" = "$KEY_PASSPHRASE" ] || die "passphrases differ"
fi
export KEY_PASSPHRASE
make_keys "$keydir" "$name ($slug) signing key"
fpr=$(primary_fingerprint "$keydir/gnupg")
cp "$keydir/repo.asc" keys/repo.asc
chmod 644 keys/repo.asc

say "Vendor keys"
fingerprint_lines=("- This repository: \`$fpr\`")
if [[ " ${enabled[*]} " == *" proton-mail "* ]]; then
  key=keys/vendor/proton-mail.asc
  [ -f $key ] || curl -fsSL --proto '=https' -o $key \
    https://proton.me/download/mail/linux/RPM-GPG-KEY-proton-mail
fi
for p in "${enabled[@]}"; do
  [ "$(toml "packages/$p.toml" trust)" = vendor-signed ] || continue
  key=$(toml "packages/$p.toml" vendor_key); want=$(toml "packages/$p.toml" vendor_fingerprint)
  PYTHONPATH=src python3 -c 'import sys;from rpmremote import keys;keys.verify_pinned(*sys.argv[1:])' \
    "$key" "$want" || { rm -f "$key"; die "vendor key for $p failed its fingerprint check"; }
  echo "$p vendor key matches the pinned fingerprint $want"
  fingerprint_lines+=("- $p (vendor): \`$want\`")
done

say "Writing configuration and pinning container images"
python3 scripts/configure.py str config/repo.toml id "$id"
python3 scripts/configure.py str config/repo.toml name "$name"
python3 scripts/configure.py str config/repo.toml base_url "$base"
python3 scripts/configure.py str config/repo.toml key_fingerprint "$fpr"
python3 scripts/configure.py readme "${fingerprint_lines[@]}"
python3 scripts/pin_images.py || ask_yes "Could not pin container images. Continue unpinned?" ||
  die "stopped; re-run setup.sh later"
PYTHONPATH=src python3 -m rpmremote validate

say "Configuring GitHub"
reviewers=null
if ask_yes "Require your manual approval for every signing run? (safer, not unattended)"; then
  reviewers="[{\"type\":\"User\",\"id\":$(gh api user --jq .id)}]"
fi
gh api -X PUT "repos/$slug/environments/release" --input - >/dev/null <<JSON
{"reviewers":$reviewers,
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
if ! gh api "repos/$slug/environments/release/deployment-branch-policies" \
    --jq '.branch_policies[].name' | grep -qx main; then
  gh api -X POST "repos/$slug/environments/release/deployment-branch-policies" -f name=main >/dev/null
fi
gh secret set GPG_SIGNING_KEY --env release < "$keydir/ci-subkey.asc"
printf %s "$KEY_PASSPHRASE" | gh secret set GPG_PASSPHRASE --env release
gh api -X POST "repos/$slug/pages" -f build_type=workflow >/dev/null 2>&1 ||
  gh api -X PUT "repos/$slug/pages" -f build_type=workflow >/dev/null
gh api -X PUT "repos/$slug/actions/permissions/workflow" \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true >/dev/null
if ! gh api "repos/$slug/rulesets" --jq '.[].name' | grep -qx protect-main; then
  gh api -X POST "repos/$slug/rulesets" --input - >/dev/null <<'JSON'
{"name":"protect-main","target":"branch","enforcement":"active",
 "conditions":{"ref_name":{"include":["~DEFAULT_BRANCH"],"exclude":[]}},
 "rules":[{"type":"deletion"},{"type":"non_fast_forward"}]}
JSON
fi

say "Committing and pushing"
git add -A config packages keys lock docker README.md
git diff --cached --quiet || git commit -m "Configure repository"
git push origin main
for w in check publish test monitor; do gh workflow enable "$w.yml" >/dev/null 2>&1 || true; done
gh workflow run check.yml --ref main

cat <<MSG

Done. Next:
  1. Move the whole folder $keydir to offline storage. It holds your primary key
     and its revocation certificate (gnupg/openpgp-revocs.d).
     Then delete it from this machine. You need it again to renew the subkey.
  2. Wait for the check workflow, then review and merge its pull requests.
  3. Publishing starts when you merge. Install instructions appear at $base
  4. Your key fingerprint: $fpr
MSG
