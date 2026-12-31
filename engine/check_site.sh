#!/usr/bin/env bash
# Step 4: let real dnf or apt read the finished repository and download every app from it, with
# signature checks on. If this fails, nothing goes live. usage: check_site.sh rpm|deb SITE_FOLDER PACKAGE...
set -euo pipefail
format=$1 site=$(realpath "$2"); shift 2
[ $# -gt 0 ] || { echo "no $format packages"; exit 0; }
box=(docker run --rm --network host -v "$site:/site:ro")

# The scripts below run inside the container, so $ must not expand here.
# shellcheck disable=SC2016
case $format in
  rpm)
    "${box[@]}" fedora:latest bash -euc '
      sed -e "s|^baseurl=.*|baseurl=file:///site/rpm/x86_64/|" \
          -e "s|^gpgkey=.*|gpgkey=file:///site/keys/repo.asc|" /site/*.repo > /etc/yum.repos.d/try.repo
      mkdir /got && cd /got
      id=$(basename /site/*.repo .repo)
      dnf -y --repo="$id" download "$@"
      rpmkeys --import /site/keys/repo.asc
      for rpm in *.rpm; do rpmkeys -K "$rpm" | tee /dev/stderr | grep -q "signatures OK"; done
      [[ $(sha256sum *.rpm | cut -d" " -f1 | sort) == "$(< /site/rpm.sha256)" ]]' _ "$@" ;;
  deb)
    "${box[@]}" debian:stable bash -euc '
      apt-get -qq update && apt-get -qq -y install ca-certificates > /dev/null
      sed "s|^Suites:.*|Suites: apt-next/|" /site/*.sources > /etc/apt/sources.list.d/try.sources
      apt_repo() { apt-get -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/try.sources -o Dir::Etc::sourceparts=- "$@"; }
      apt_repo -o APT::Update::Error-Mode=any update
      mkdir /got && cd /got
      apt_repo download "$@"
      ls
      [[ $(sha256sum *.deb | cut -d" " -f1 | sort) == "$(< /site/deb.sha256)" ]]' _ "$@" ;;
  *) echo "unknown format $format" >&2; exit 1 ;;
esac
