# Make your own

You need a GitHub account with two-factor sign-in and a Linux computer.

## 1. Copy the template

[Create a public copy](https://github.com/Correlander/rpms-galore/generate).
Use a short name with letters, numbers and dashes. It becomes the repository name in dnf and apt.

Every TOML file in `packages/` is an app you redistribute. Check its license. Delete apps
you don't want, copy in others from [examples](../examples) or [write your own](adding-a-package.md).

## 2. Protect your signing key

In **Settings > Environments**, create `release`. Choose **Selected branches and tags** and add
only the branch `main`. Leave required reviewers off for automatic updates.

Make a dedicated signing key on your Linux computer. Use a unique name if you already have one.

```
gpg --batch --passphrase '' --quick-gen-key "my packages" rsa4096 sign never
gpg --fingerprint "my packages"
gpg --armor --export-secret-keys "my packages"
```

Save the fingerprint and keep a secure backup of the key. Under **release > Environment secrets**,
add `GPG_SIGNING_KEY` and paste the private key block from the last command. Keep it out of files,
issues, variables and repository secrets. For an existing protected key add `GPG_PASSPHRASE` here too.

## 3. Turn it on

1. In **Settings > Pages**, set **Source** to **GitHub Actions**. Restrict the `github-pages`
   environment to `main` too.
2. Leave release immutability off while creating the two APT indexes. Select **Actions > update >
   Run workflow** on `main`.
3. When the run succeeds, open `https://YOUR-NAME.github.io/YOUR-REPO/`. Compare the fingerprint
   with your local copy before using the install commands.
4. Once `apt` and `apt-next` exist, enable **Settings > General > Release immutability**. It
   protects future releases. Those two existing indexes must stay mutable. For RPM only, you can
   enable it immediately.

Updates now run daily. The job signs packages without waiting for you.

## Lock it down

Anyone who can change what runs on `main` can affect your computers.

- In **Settings > Actions > General**, restrict external actions to GitHub, require full commit
  SHA pins and choose read-only workflow permissions.
- Open a pull request to run **test**. In **Settings > Rules > Rulesets**, protect the default
  branch. Block deletion and force pushes. Require a pull request with zero approvals and passing
  `engine` and `packages` checks from GitHub Actions. These rules apply to code changes.
- For manual signing approval, add a required reviewer to `release`. This pauses automation.

## Options

Set these in **Settings > Secrets and variables > Actions > Variables** and run **update** again.

| Variable | Default | Effect |
| --- | --- | --- |
| `PUBLISH_RPM` | `true` | Publish for dnf |
| `PUBLISH_APT` | `true` | Publish for apt |
| `WAIT_DAYS` | `3` | Wait this many days when the vendor supplies a release date |
| `KEEP_VERSIONS` | `3` | Versions kept in each index per app |

Choose at least one format. For an urgent update, run **update** by hand and tick the box.
