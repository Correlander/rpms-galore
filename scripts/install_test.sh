#!/usr/bin/env bash
# Install and remove every candidate package in a clean, disposable container.
# Runs with no secrets. Failures are listed in <work>/install_failed.txt.
set -euo pipefail
work=${1:?usage: install_test.sh WORKDIR}
failed="$work/install_failed.txt"
rm -f "$failed"

candidates=$(python3 - "$work/report.json" <<'PY'
import json, sys
for r in json.load(open(sys.argv[1]))["results"]:
    if r["status"] == "candidate":
        print(r["file"], r["package"])
PY
)
results=$(mktemp)
if [ -n "$candidates" ]; then
  for dockerfile in docker/install-*.Dockerfile; do
    image="rpmremote-$(basename "$dockerfile" .Dockerfile)"
    docker build -q -t "$image" -f "$dockerfile" docker >/dev/null
    while read -r file name; do
      # Candidates may be unsigned at this point, and Fedora 45 enforces signatures,
      # so relax that inside this throwaway container only. The hash is already verified.
      # shellcheck disable=SC2016
      docker run --rm -v "$(realpath "$work/files"):/pkgs:ro" "$image" sh -c '
        echo "%_pkgverify_level digest" > /etc/rpm/macros.installtest
        dnf -y install --no-gpgchecks --setopt=localpkg_gpgcheck=0 "/pkgs/$1" &&
        dnf -y remove "$2"' _ "$file" "$name" \
        </dev/null || echo "$file" >> "$results"
    done <<< "$candidates"
  done
fi
mv "$results" "$failed"   # present only if every test ran
