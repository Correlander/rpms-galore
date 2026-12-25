# rpm-remote-template

Run your own signed RPM repository for Linux apps that ship an `.rpm` but no repository.
Ships with definitions for **Proton Pass** and **Proton Mail**. GitHub Actions, Releases and
Pages do the work; there is no server.

Unofficial. Not affiliated with or endorsed by Proton AG. This template contains no
vendor software.

## What it guarantees, and what it does not

It serves the bytes the vendor served, checked against the vendor's published SHA-512,
recorded in `lock/`, and delivered through a repository you control and sign. It **cannot**
prove the vendor's own servers were not compromised. See [docs/design.md](docs/design.md).

| Package | Trust mode | Meaning |
| --- | --- | --- |
| proton-mail | `vendor-signed` | Proton's signature is verified; the file is published unchanged |
| proton-pass | `resign` | No vendor signature is documented; your key vouches for it |

## Key fingerprints

<!-- fingerprints:start -->
- This repository: `557ADA17F8E7021DC322BBBEB08E776D60D5F130`
- proton-mail (vendor): `1C27DF7A717BCBCAC760A84C0DB4B0701E5FB04A`
<!-- fingerprints:end -->

## Set up (repository owner)

You need `git`, `gh` (logged in), `gpg`, `curl` and Python 3.11 or newer. The repository must
be public.

1. Get your own copy on GitHub, on a branch named `main`:
   - **From the template page:** click **Use this template** (not Fork), then clone the result.
   - **From the downloaded files:** run this in the extracted folder:

         git init -b main && git add -A && git commit -m "Initial commit"
         gh repo create my-rpms --public --source . --push

2. Run `bash setup.sh`. It asks which packages to enable, creates your signing key, configures
   secrets, Pages and branch protection, pins container images, and starts the first check.
3. Move the key folder to offline storage, as setup tells you.
4. Wait for the check run. Open each pull request, read the install scripts and file
   summary, then merge. **The first version of every package always needs you.**
5. Publishing runs on merge. Your install page is `https://<you>.github.io/<repo>`.

To let other people copy your version, tick **Template repository** in the repository settings.

## Install (on a machine)

Open your repository's Pages site, compare its fingerprints with this README, then add the
`.repo` file as shown there. After that, `sudo dnf upgrade` handles updates.

On Atomic desktops use `rpm-ostree install <package>`. That path is not covered by the tests.

## How it works

**check** runs every 6 hours with no secrets. It reads the feed, picks the newest stable, fully
rolled out release past the 3-day cooldown, verifies it, inspects it and test installs it. If
nothing risky changed and `auto_publish` is on, it commits the new version to `lock/`. Anything
else becomes a pull request.

**publish** signs with your key but never runs package code. A separate job without the key
installs from the finished repository in clean containers. Only then does it deploy to Pages,
and it finishes by verifying what is actually being served.

For an urgent security fix, run the check workflow by hand with `skip_cooldown`.

## Add a package

Copy a file in `packages/`, name it exactly after the RPM's header name, and set the feed
fields. Only JSON feeds that publish a SHA-512 are supported. Unknown keys are rejected. Then:

    PYTHONPATH=src python3 -m rpmremote validate

For a `vendor-signed` package, commit the vendor's public key under `keys/vendor/` and take the
fingerprint from the vendor's documentation, not from the key file itself.

To reject a version, add it to `blocked_versions` and close its pull request.

## Test

    PYTHONPATH=src python3 -m unittest discover -s tests/unit -t .
    docker build -t rpmremote-test -f docker/test.Dockerfile docker
    docker run --rm -e PYTHONPATH=src -e REQUIRE_RPM=1 -v "$PWD:/src:ro" -w /src \
      rpmremote-test python3 -B -m unittest discover -s tests/integration -t .

## Troubleshooting

| Message | Fix |
| --- | --- |
| `header is X.x86_64, expected Y` | The RPM's real name is X. Rename the package file to `X.toml` and set `name = "X"`. |
| `test install ... failed` | Read the check job log. An install script may not work in a container. |
| `signature missing or untrusted` | Do not bypass it. See [docs/operations.md](docs/operations.md). |
| Two pull requests for one package conflict | Merge the newer one and close the older. |
| Scheduled runs stopped | GitHub disables them after 60 idle days. Re-enable them in the Actions tab. |

## Licensing

The template is MIT. Each mirrored application has its own license and trademark terms.
**Check them before enabling a package**, because publishing a mirror is redistribution.
