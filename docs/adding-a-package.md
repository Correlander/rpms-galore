# Adding an app

Add `packages/NAME.toml`, where `NAME` is the package's real name (what you would type after
`dnf install`). If you guess wrong, the error tells you the right one.

The file answers one question: **what is the newest version, and where are its files?** Checking,
signing, indexing and testing are the same for every app. Pick the kind of source that fits.

## The app is released on GitHub

```toml
[source]
type = "github"
repo = "owner/name"

[rpm]
match = "*x86_64.rpm"

[deb]
match = "*amd64.deb"
```

`match` is only needed when a release has several `.rpm` or `.deb` files.

## The vendor publishes a JSON file

```toml
[source]
type = "json"
url = "https://example.com/version.json"
list = "Releases"                      # where the list of versions is
only = { Channel = "Stable" }          # optional: use only entries with these values
version = "Version"                    # the rest are the names used inside each entry
date = "ReleaseDate"                   # optional, but WAIT_DAYS needs it
files = "File"                         # the list of files
file_url = "Url"
file_sha512 = "Sha512CheckSum"         # or file_sha256
```

[`proton-mail.toml`](../packages/proton-mail.toml) is a working example.

## Anything else

Write a small script that prints the answer:

```toml
[source]
type = "script"
run = "myapp.sh"
```

`packages/myapp.sh` must print this. Leave out `rpm` or `deb` if there is none:

```json
{"version": "1.2.3", "date": "2026-12-01",
 "rpm": {"url": "https://example.com/myapp.rpm", "sha256": "..."},
 "deb": {"url": "https://example.com/myapp.deb", "sha256": "..."}}
```

The script never sees your signing key. The checksum must come from the vendor. If you work it out
from the file you just downloaded, it proves nothing.

## The vendor signs its RPM

Save the vendor's public key as `packages/NAME.asc` and add its fingerprint, taken from the vendor's
documentation:

```toml
[rpm]
signed_by = "1C27DF7A717BCBCAC760A84C0DB4B0701E5FB04A"
```

## Try it

Open a pull request or push a branch. The **test** workflow downloads and checks the real package
without publishing. Merging to `main` publishes it.
