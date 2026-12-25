#!/usr/bin/env bash
# Key generation shared by setup.sh, rotate_subkey.sh and the tests. Source this file.
# The passphrase is read from KEY_PASSPHRASE and never placed on a command line.

_gpg() { # _gpg HOME args...
  local home=$1; shift
  gpg --homedir "$home" --batch --pinentry-mode loopback --passphrase-fd 3 "$@" \
    3<<<"$KEY_PASSPHRASE"
}

primary_fingerprint() {
  gpg --homedir "$1" --batch --with-colons --list-secret-keys |
    awk -F: '$1=="sec"{want=1} want && $1=="fpr" && !done{print $10; done=1}'
}

newest_subkey() {
  gpg --homedir "$1" --batch --with-colons --list-secret-keys |
    awk -F: '$1=="ssb"{want=($2!="r" && $2!="e"); created=$6; next}
             want && $1=="fpr"{if (created+0 >= best) {best=created+0; fpr=$10}; want=0}
             END{print fpr}'
}

make_keys() { # make_keys KEYDIR "User ID"
  local dir=$1 uid=$2 home="$1/gnupg" fpr
  mkdir -p "$home"; chmod 700 "$dir" "$home"
  if [ -z "$(primary_fingerprint "$home")" ]; then
    _gpg "$home" --quick-generate-key "$uid" rsa4096 cert never
  fi
  if [ -z "$(newest_subkey "$home")" ]; then
    fpr=$(primary_fingerprint "$home")
    _gpg "$home" --quick-add-key "$fpr" rsa4096 sign 2y
  fi
  export_keys "$dir"
}

export_keys() { # public key, CI subkey (newest only) and offline backup
  local dir=$1 home="$1/gnupg" fpr sub
  fpr=$(primary_fingerprint "$home"); sub=$(newest_subkey "$home")
  if [ -z "$fpr" ] || [ -z "$sub" ]; then echo "key generation incomplete" >&2; return 1; fi
  (umask 077
   gpg --homedir "$home" --batch --yes --armor --output "$dir/repo.asc" --export "$fpr"
   _gpg "$home" --yes --armor --output "$dir/ci-subkey.asc" --export-secret-subkeys "$sub!"
   _gpg "$home" --yes --armor --output "$dir/primary-secret-BACKUP.asc" --export-secret-keys "$fpr")
}
