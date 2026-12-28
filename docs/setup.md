# Make your own

You need a GitHub account and a Linux computer.

## 1. Copy the template

[Create a copy](https://github.com/Correlander/rpms-galore/generate) and make it **public**. Its name becomes
your repository's name in dnf and apt.

## 2. Add your signing key

On your Linux computer:

```
gpg --batch --passphrase '' --quick-gen-key "my packages" rsa4096 sign never
gpg --armor --export-secret-keys "my packages"
```

In your copy, go to **Settings > Secrets and variables > Actions > New repository secret**. Name it
`GPG_SIGNING_KEY` and paste everything the second command printed.

Use a secret, not a variable: variables are visible. Keep a backup too, because GitHub won't show the key
again. If your key has a passphrase, save that as the secret `GPG_PASSPHRASE`.

## 3. Choose your apps

Every file in `packages/` is an app you publish. Delete the ones you don't want, and copy in others from
[`examples/`](../examples) or [write your own](adding-a-package.md).

## 4. Turn it on

1. **Settings > Pages**: set **Source** to **GitHub Actions**.
2. **Actions > update**: click **Run workflow**.

When it finishes, open `https://YOUR-NAME.github.io/YOUR-REPO` for the commands that add your repository to a
computer.

## Options

Add these under **Settings > Secrets and variables > Actions > Variables**, then run **update** again.

| Variable | Default | |
| --- | --- | --- |
| `PUBLISH_RPM` | `true` | Publish for dnf |
| `PUBLISH_APT` | `true` | Publish for apt |
| `WAIT_DAYS` | `3` | Days to wait before taking a new version, in case it is withdrawn |
| `KEEP_VERSIONS` | `3` | Versions of each app you can still install |

To take an urgent update without waiting, run **update** by hand and tick the box.

## Lock it down

Anyone who can change your repository can install software on your computers.

- Use two-factor sign-in on GitHub.
- **Settings > Environments > release**: allow only the `main` branch, and keep the key there instead of in the
  repository secrets. To approve every update yourself, add yourself as a required reviewer.
- **Settings > Rules > Rulesets**: block force pushes to `main`, and deleting it.
- **Settings > Actions > General**: allow only actions created by GitHub, pinned to a full-length commit SHA.
- Leave **release immutability** off. The apt index is a release that changes with every update.
