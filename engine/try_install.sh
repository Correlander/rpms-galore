#!/usr/bin/env bash
# Step 3: install each app in its own clean container, with signature checks on, before it goes live.
# usage: try_install.sh rpm|deb SITE_FOLDER PACKAGE...
set -euo pipefail
format=$1 site=$(realpath "$2"); shift 2
[ $# -gt 0 ] || { echo "no $format packages to test"; exit 0; }

# The scripts below run inside the container, so $ must not expand here.
# shellcheck disable=SC2016
try() {
  case $format in
    rpm)
      # Vendors assume a desktop, so add what every desktop has. SYSTEMD_OFFLINE lets install scripts
      # call systemctl although no services run here.
      docker run --rm --network host -e SYSTEMD_OFFLINE=1 -v "$site:/site:ro" fedora:latest bash -euc '
        dnf -y -q install systemd desktop-file-utils > /dev/null
        sed -e "s|^baseurl=.*|baseurl=file:///site/rpm/x86_64/|" \
            -e "s|^gpgkey=.*|gpgkey=file:///site/keys/repo.asc|" /site/*.repo > /etc/yum.repos.d/try.repo
        dnf -y install "$1"
        rpm -q "$1"' _ "$1" ;;
    deb)
      docker run --rm --network host -e SYSTEMD_OFFLINE=1 -e DEBIAN_FRONTEND=noninteractive -v "$site:/site:ro" debian:stable bash -euc '
        apt-get -qq update && apt-get -qq -y install ca-certificates > /dev/null
        sed "s|^Suites:.*|Suites: apt-next/|" /site/*.sources > /etc/apt/sources.list.d/try.sources
        apt-get -o APT::Update::Error-Mode=any update
        apt-get -y --no-install-recommends install "$1"
        dpkg -s "$1" | grep -E "^(Package|Status|Version):"' _ "$1" ;;
    *) echo "unknown format $format" >&2; return 1 ;;
  esac
}

failed=()
for name; do
  echo "== $name ($format)"
  try "$name" || failed+=("$name")
done
if [ ${#failed[@]} -gt 0 ]; then
  echo "::error::Could not install: ${failed[*]} ($format)"
  exit 1
fi
