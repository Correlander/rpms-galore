#!/usr/bin/env bash
# Install one new package file in a clean container. usage: try_install.sh rpm|deb FOLDER FILE
set -euo pipefail
format=$1 folder=$(realpath "$2") file=$3

# SYSTEMD_OFFLINE lets install scripts call systemctl although no services run here.
box=(docker run --rm -e SYSTEMD_OFFLINE=1 -v "$folder:/new:ro")

# The scripts below run inside the container, so $ must not expand here.
# shellcheck disable=SC2016
case $format in
  rpm)  # vendors assume a desktop, so add what every desktop has
    "${box[@]}" fedora:latest bash -euc '
      dnf -y -q install systemd desktop-file-utils > /dev/null
      dnf -y install "/new/$1"
      rpm -q "$(rpm -qp --nosignature --qf "%{NAME}" "/new/$1")"' _ "$file" ;;
  deb)
    "${box[@]}" -e DEBIAN_FRONTEND=noninteractive debian:stable bash -euc '
      apt-get -qq update
      apt-get -y --no-install-recommends install "/new/$1"
      dpkg -s "$(dpkg-deb -f "/new/$1" Package)" | grep -x "Status: install ok installed"' _ "$file" ;;
  *) echo "unknown format $format" >&2; exit 1 ;;
esac
