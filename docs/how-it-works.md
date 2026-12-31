# How it works

The **update** workflow runs daily and after changes to your apps, engine or guides.

1. **Find** checks downloads against vendor checksums, package names, architectures and any configured vendor signature.
2. **Try** installs new files in clean Fedora or Debian containers without the signing key.
3. **Sign** signs RPMs, records and indexes. All files are attached before publishing a release.
   A format that passes later gets a separate release. Existing files stay in place.
4. **Check** uses dnf and apt with only your repository enabled for downloads. It checks the files
   selected against the expected SHA-256 hashes.
5. **Go live** updates APT, deploys Pages, checks public metadata and promotes the package releases.

## When a run fails

Open **Actions > update** for details. Apps that fail discovery or installation keep their last
published version when available. Other apps can still update. The next scheduled run retries.

APT and Pages switch separately. Clients may briefly need to retry an update. If the APT upload or
Pages deployment fails, the workflow tries to restore the previous APT files. A hard cancellation
can interrupt recovery. Run **update** to rebuild both indexes immediately or wait for the daily retry.
A failed public check after deployment can leave the new version live.

## What to trust

- Choose vendors carefully. Checksums from a compromised vendor can match compromised files.
- Files without vendor checksums need an explicit opt-in. Missing dates skip the waiting period.
- By default updates go live automatically. [Approval is optional](setup.md#lock-it-down).
- Package records are signed. A rebuild checks those signatures and the stored package hashes.
  The two original unsigned Proton records are pinned by digest in their app files.
- If the vendor changes the recorded checksum for the same version, investigate before replacing it.

## Common jobs

- **Withdraw an app immediately.** Remove its TOML file through a pull request. Merge when checks
  pass and verify the update run. Even the last removal publishes signed empty indexes. This stops
  installs from the refreshed indexes. It leaves existing installations and release downloads intact.
- **Withdraw one version.** Add its exact version to `exclude` under `[source]`, for example
  `exclude = ["1.2.3"]`. Existing clients do not automatically downgrade.
- **Change signing keys.** For an independent new key, start a fresh copy, verify its fingerprint
  and replace the old repository configuration on each computer. Old records require the old key.

## Upkeep

Dependabot groups action updates quarterly. Review the changes and tests before merging.
When GitHub retires Ubuntu 26.04, update both workflows. If a vendor moves its files,
update that app's definition.

Template copies are independent. Review engine, workflow and guide changes before bringing them
over. Keep your own packages. For an older unsigned release, verify its file hashes against your
previously authenticated index before pinning the SHA-256 of `release.json` under `[legacy]`
using the exact release tag as the key. Never pin a record on the strength of that record alone.
