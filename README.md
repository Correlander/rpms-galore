# Your own dnf and apt repository

Some Linux apps ship an `.rpm` or `.deb` but no repository, so they never update with the rest of
your system. This template checks the vendor every day and publishes new versions to a
repository you own. It runs entirely on GitHub, for free.

Each app is one small file in [`packages/`](packages). Proton Mail and Proton Pass are included.

## Set up

1. **Copy it.** Click **Use this template** and make the new repository public.
2. **Add a signing key.** On any Linux computer, run these two commands:

   ```
   gpg --batch --passphrase '' --quick-gen-key "my packages" rsa4096 sign never
   gpg --armor --export-secret-keys "my packages"
   ```

   Copy everything the second one prints into a new secret called `GPG_SIGNING_KEY`, under
   **Settings > Secrets and variables > Actions**. Keep a private backup too.
3. **Turn on the website.** Under **Settings > Pages**, set **Source** to **GitHub Actions**.
4. **Start it.** Under **Actions > update**, click **Run workflow**.

When it finishes, your website at `https://YOUR-NAME.github.io/YOUR-REPO` shows the commands that
add the repository to a computer.

## Settings

All optional. Add them as **variables** under **Settings > Secrets and variables > Actions**, then
run the update workflow.

| Variable | Default | What it does |
| --- | --- | --- |
| `PUBLISH_RPM` | `true` | Publish for dnf (Fedora, Nobara) |
| `PUBLISH_APT` | `true` | Publish for apt (Debian, Ubuntu) |
| `PACKAGES` | all | Only these, for example `proton-mail proton-pass` |
| `WAIT_DAYS` | `3` | Leave a new version alone this long, in case the vendor withdraws it |
| `KEEP_VERSIONS` | `3` | How many versions of each app can be installed |

If an app offers only one format, only that one is published.

## Add an app

Add one file to `packages/`. [This guide](docs/adding-a-package.md) explains how. To publish one of the
ready-made apps in [`examples/`](examples), copy its file into `packages/`.

## What you are trusting

- Every file must match the checksum the vendor publishes, and really be the package it claims to
  be. If the vendor signs its RPM, that signature is checked as well. You can choose to allow an app
  whose vendor gives no checksum; its releases then say it was not checked.
- If a vendor changes a file after releasing it, you get an error and your copy stays as it was.
- Your key signs the RPMs and both indexes, so dnf and apt refuse anything altered later.
- New versions are installed in clean Fedora and Debian containers before they go live.
- **It cannot tell if the vendor itself was hacked.** You would get what the vendor published.
- **Updates go out without asking you.** To approve each one, go to
  **Settings > Environments > release** and add yourself as a required reviewer. The run summary
  shows the commands each package runs when it is installed.
- Anyone who gets into your GitHub account can publish to your computers. Use two-factor sign-in.

When something goes wrong the run fails, GitHub emails you, and the live repository stays as it was.

Publishing someone else's app is redistribution, so check its license first. Only 64-bit
Intel/AMD packages are supported.
