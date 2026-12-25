# Settings

Everything here is optional.

## What gets published

Add these as **variables** under **Settings > Secrets and variables > Actions**, then run the
**update** workflow.

| Variable | Default | What it does |
| --- | --- | --- |
| `PUBLISH_RPM` | `true` | Publish for dnf (Fedora, Nobara) |
| `PUBLISH_APT` | `true` | Publish for apt (Debian, Ubuntu) |
| `PACKAGES` | all | Only these, for example `proton-mail proton-pass` |
| `WAIT_DAYS` | `3` | Leave a new version alone this long, in case the vendor withdraws it |
| `KEEP_VERSIONS` | `3` | How many versions of each app can be installed |

If an app offers only one format, only that one is published.

## Protecting your repository

GitHub does not copy settings to a new repository, so each copy needs its own. Whoever can change your
repository can publish to your computers, so these are worth the few clicks:

- **Two-factor sign-in** on your GitHub account. This one matters most.
- **Settings > Rules > Rulesets**: a branch ruleset for the default branch with **Restrict deletions**
  and **Block force pushes**.
- **Settings > Actions > General**: allow only actions created by GitHub, require actions to be pinned to
  a full-length commit SHA, and set workflow permissions to **Read repository contents**. Everything here
  already works that way.
- **Settings > Environments > release**: under **Deployment branches**, allow only `main`. If you also move
  the `GPG_SIGNING_KEY` secret here, no other branch can use your key. To approve each update yourself,
  add yourself as a required reviewer.
- **Settings > General**: turn off **Wikis** and **Projects** if you don't use them.

Leave **release immutability** off. It locks a release for good, and the `apt` release has to change with
every update. Altered packages are caught anyway: each one is compared with its recorded checksum on every
update, and dnf and apt check the signatures.
