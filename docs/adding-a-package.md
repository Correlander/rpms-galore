# Adding an app

Create `packages/NAME.toml`, where `NAME` is what you would type after `dnf install`. The file says where to
find the newest version. Pick the case that fits.

## It is released on GitHub

```toml
[source]
type = "github"
repo = "owner/name"

[rpm]
match = "*x86_64.rpm"

[deb]
match = "*amd64.deb"
```

Leave out `match` if each release has only one `.rpm` and one `.deb`.

## The vendor has a JSON file

This is Proton Pass:

```toml
[source]
type = "json"
url = "https://proton.me/download/PassDesktop/linux/x64/version.json"
list = "Releases"                      # where the versions are
only = { CategoryName = "Stable", RolloutPercentage = 1 }   # optional: skip other entries
version = "Version"                    # the names used in each entry
date = "ReleaseDate"                   # optional, but WAIT_DAYS needs it
files = "File"
file_url = "Url"
file_sha512 = "Sha512CheckSum"         # or file_sha256
```

## There is only a download link

```toml
[source]
type = "link"
rpm = "https://example.com/download?format=rpm"
deb = "https://example.com/download?format=deb"
allow_no_checksum = true
```

This works if the link leads to an address with the version number in it. `allow_no_checksum` works with every
type. It means nobody checks that the download is what the vendor made.

## None of these

```toml
[source]
type = "script"
run = "myapp.sh"
```

Write `packages/myapp.sh` so that it prints this. Leave out `rpm` or `deb` if there is none:

```json
{"version": "1.2.3", "date": "2026-12-01",
 "rpm": {"url": "https://example.com/myapp.rpm", "sha256": "..."},
 "deb": {"url": "https://example.com/myapp.deb", "sha256": "..."}}
```

Take the checksum from the vendor. One you calculate from the download proves nothing.

## Extras

If apt uses a different name:

```toml
[deb]
name = "name-in-apt"
```

If the vendor signs its RPM, save its public key as `packages/NAME.asc` and add the key's fingerprint:

```toml
[rpm]
signed_by = "1C27DF7A717BCBCAC760A84C0DB4B0701E5FB04A"
```

## Test and publish

Open a pull request with your file. The **test** check installs the app on Fedora and Debian without
publishing anything. Merge it to publish.
