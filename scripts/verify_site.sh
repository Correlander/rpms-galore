#!/usr/bin/env bash
# Install from the built repository with both signature checks on, before it is deployed.
set -euo pipefail
site=$(realpath "${1:?usage: verify_site.sh SITEDIR}")

for dockerfile in docker/install-*.Dockerfile; do
  image="rpmremote-$(basename "$dockerfile" .Dockerfile)"
  docker build -q -t "$image" -f "$dockerfile" docker >/dev/null
  # shellcheck disable=SC2016
  docker run --rm -v "$site:/site:ro" "$image" bash -euc '
    shopt -s nullglob
    rpms=(/site/rpm/*/*.rpm)
    [ ${#rpms[@]} -gt 0 ] || { echo "no packages in site" >&2; exit 1; }
    dir=$(dirname "${rpms[0]}")
    keys="file:///site/keys/repo.asc"
    for k in /site/keys/vendor/*.asc; do keys="$keys file://$k"; done
    printf "[candidate]\nname=candidate\nbaseurl=file://%s\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=%s\n" \
      "$dir" "$keys" > /etc/yum.repos.d/candidate.repo
    names=$(rpm -qp --nosignature --qf "%{NAME}\n" "${rpms[@]}" | sort -u)
    dnf -y install $names
    rpm -q $names
  '
done
