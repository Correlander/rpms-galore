# Operations runbook

| Event | What to do |
| --- | --- |
| Check fails | An issue is opened or updated. The live repository is unchanged. |
| `INCIDENT: vendor changed the file` | Do not edit the lock file. Keep the old release and ask the vendor. |
| Vendor changes JSON or URLs | Update the package file and add a test fixture. |
| Bad release published | Set `auto_publish = false`, add it to `blocked_versions`, push. Affected machines run `sudo dnf downgrade <package>`. |
| Vendor rotates its key | Confirm the new fingerprint in vendor documentation, then update the key file and `vendor_fingerprint`. |
| Vendor starts its own repository | Set `enabled = false` and tell users to switch. |
| A new Fedora release appears | Update the tags in `docker/`, then run `python3 scripts/pin_images.py`. |

If you block or disable the only published package, the workflow stops deploying rather than
publishing an empty repository, so the old site stays up. Unpublish it under Settings > Pages.

## Routine subkey renewal

The check job warns 60 days before expiry. Bring your key folder online and run:

    bash scripts/rotate_subkey.sh /path/to/keydir

Clients must then re-import the key: `sudo rpm --import https://<you>.github.io/<repo>/keys/repo.asc`.
On rpm older than version 6, remove the old key first (`rpm -q gpg-pubkey`, then `sudo rpm -e`).

## Subkey leaked

1. Secure the GitHub account. Delete both `release` environment secrets.
2. Offline, run `gpg --homedir KEYDIR/gnupg --edit-key FINGERPRINT`, then `key N`, `revkey`,
   `save`, where N is the leaked subkey's position in the list.
3. Run `bash scripts/rotate_subkey.sh KEYDIR --compromised`. It adds a subkey and starts a new
   signing epoch, which re-signs every retained package.
4. Audit every release and workflow run. Delete releases signed with the leaked subkey.
5. Tell users to re-import the key as above and run `sudo dnf clean all`.

## Primary key lost or leaked

1. Raise `signing_epoch` by one, and set `base_url = ""` and `key_fingerprint = ""`, in
   `config/repo.toml`.
2. Move the old key folder away and run `bash setup.sh` again. This clears `lock/`, so every
   package is reviewed anew.
3. Every client must enrol the new fingerprint by hand.

## Monitoring from your own machine

GitHub can stop scheduled workflows, so check from outside too:

    git clone <your repo> ~/rpm-remote
    mkdir -p ~/.config/systemd/user
    cp ~/rpm-remote/contrib/monitor.* ~/.config/systemd/user/
    systemctl --user enable --now monitor.timer
