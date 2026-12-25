#!/usr/bin/env bash
# Step 3: install everything in clean containers, with signature checks on, before it goes live.
# usage: try_install.sh rpm|deb SITE_FOLDER PACKAGE...
set -euo pipefail
format=$1 site=$(realpath "$2"); shift 2
[ $# -gt 0 ] || { echo "no $format packages to test"; exit 0; }

# The scripts below run inside the container, so $ must not expand here.
# shellcheck disable=SC2016
case $format in
  rpm)
    docker run --rm --network host -v "$site:/site:ro" fedora:latest bash -euc '
      sed -e "s|^baseurl=.*|baseurl=file:///site/rpm/x86_64/|" \
          -e "s|^gpgkey=.*|gpgkey=file:///site/keys/repo.asc|" /site/*.repo > /etc/yum.repos.d/try.repo
      dnf -y install "$@"
      rpm -q "$@"' _ "$@" ;;
  deb)
    docker run --rm --network host -e DEBIAN_FRONTEND=noninteractive -v "$site:/site:ro" debian:stable bash -euc '
      apt-get -qq update && apt-get -qq -y install ca-certificates > /dev/null
      sed "s|^Suites:.*|Suites: apt-next/|" /site/*.sources > /etc/apt/sources.list.d/try.sources
      apt-get -o APT::Update::Error-Mode=any update
      apt-get -y --no-install-recommends install "$@"
      dpkg -s "$@" | grep -E "^(Package|Status|Version):"' _ "$@" ;;
  *) echo "unknown format $format" >&2; exit 1 ;;
esac
