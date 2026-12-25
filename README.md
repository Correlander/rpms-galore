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
add the repository to a computer. The guides below are on it too.

## Add or remove an app

Copy a ready-made file from [`examples/`](examples) into `packages/`, or [write your
own](docs/adding-a-package.md). To stop publishing an app, delete its file.

## Guides

- [Adding an app](docs/adding-a-package.md)
- [How it works, and what you are trusting](docs/how-it-works.md)
- [Settings](docs/settings.md)

Publishing someone else's app is redistribution, so check its license first. Only 64-bit
Intel/AMD packages are supported.
