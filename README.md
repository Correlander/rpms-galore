# Your own dnf and apt repository

Some Linux apps ship an `.rpm` or `.deb` but no repository, so they never update with the rest of
your system. This template checks the vendor every day and publishes new versions to a
repository you own. It runs entirely on GitHub, for free.

## Make your own

1. [Copy the template](https://github.com/Correlander/rpms-galore/generate) and make the copy public.
2. Make a signing key and save it as the secret `GPG_SIGNING_KEY`.
3. Turn on GitHub Pages.
4. Choose your apps and run the **update** workflow.

**[The setup guide](docs/setup.md) explains each step**, with the commands to run and where to click.

Your website, `https://YOUR-NAME.github.io/YOUR-REPO`, then shows the commands that add your repository to
a computer.

## Add or remove an app

Each app is one small file in [`packages/`](packages). Proton Mail and Proton Pass are there to start with.
Copy a ready-made file from [`examples/`](examples), or [write your own](docs/adding-a-package.md). To stop
publishing an app, delete its file.

## Guides

- [Make your own](docs/setup.md)
- [Adding an app](docs/adding-a-package.md)
- [How it works, and what you are trusting](docs/how-it-works.md)
- [Settings](docs/settings.md)

Publishing someone else's app is redistribution, so check its license first. Only 64-bit
Intel/AMD packages are supported.
