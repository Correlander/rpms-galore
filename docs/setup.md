# Make your own

This gives you a repository of your own, with your own key and your own choice of apps. It takes about ten
minutes. You need a GitHub account, and a Linux computer for step 2.

## 1. Copy the template

[Create your copy](https://github.com/Correlander/rpms-galore/generate) and make it **public**. Its name
becomes the name of your dnf and apt repository.

GitHub may email you that a first run failed. That is expected until you finish step 4.

## 2. Make your signing key

The key proves to dnf and apt that packages come from you. Nobody else's key works for your copy, and yours
is not in the template. On your Linux computer, run:

```
gpg --batch --passphrase '' --quick-gen-key "my packages" rsa4096 sign never
gpg --armor --export-secret-keys "my packages"
```

The second command prints your **private** key. Copy all of it, including the `BEGIN` and `END` lines.

In your copy on GitHub, go to **Settings > Secrets and variables > Actions**, choose the **Secrets** tab and
click **New repository secret**. Name it `GPG_SIGNING_KEY`, paste the key and save.

- **It must be a secret, not a variable.** GitHub hides secrets but shows variables as plain text. Anyone who
  has this key can sign packages your computers will trust.
- **Keep a private backup**, for example in a password manager. GitHub never shows a secret again.
- The **public** half needs no setup. It is published on your website for you.
- If you use a key that has a passphrase, add that as a second secret called `GPG_PASSPHRASE`.

## 3. Turn on your website

Under **Settings > Pages**, set **Source** to **GitHub Actions**.

## 4. Choose your apps and start

Everything in `packages/` gets published. Proton Mail and Proton Pass are there to start with: delete the
files of any app you don't want, and copy in others from [`examples/`](../examples), or
[add your own](adding-a-package.md).

Then go to **Actions > update** and click **Run workflow**. When it finishes, open
`https://YOUR-NAME.github.io/YOUR-REPO`. It shows your key's fingerprint and the commands that add your
repository to a computer.

New versions now arrive by themselves every day.

## What is yours and what is the template's

| Yours, set in your copy | Where |
| --- | --- |
| Signing key | Secret `GPG_SIGNING_KEY` |
| Which apps you publish | Files in `packages/` |
| [Options](settings.md), such as rpm only or apt only | Variables, all optional |

Everything else is the same in every copy. A copy does not receive later changes to the template.

GitHub does not copy secrets, variables, releases or settings, so [protect your copy](settings.md) too.

## If you lose or replace the key

Replace the `GPG_SIGNING_KEY` secret. Packages you already published are still signed with the old key, so
delete their releases (not the `apt` one) and run the workflow again to sign them with the new one. On each
computer, run the commands on your website again and accept the new key.
