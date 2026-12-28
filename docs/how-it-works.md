# How it works

The **update** workflow runs daily, and whenever you change an app:

1. **Find:** download new versions and check them against the vendor's checksum.
2. **Try:** install each one in a clean Fedora or Debian container.
3. **Sign:** sign them with your key and store them under **Releases**.
4. **Check:** have real dnf and apt read the new repository and download every app.
5. **Go live.**

## When a run fails

GitHub emails you, and the run says why.

- **One app failed:** it is left out, and the version you already publish stays. Other apps still update.
  It is tried again the next day.
- **Anything else failed:** nothing changes for your computers.

## What it can't protect you from

- If a vendor is hacked, you get what the vendor published.
- Some vendors give no checksum. Those apps only work if you allow it, and are marked as not checked.
- Updates go live without asking you, unless you [turn on approval](setup.md#lock-it-down).

If a vendor swaps a file after releasing it, or someone alters one of yours, the run fails instead of
publishing it.

## Upkeep

Usually none. Three things can need you:

- **An app's file stops working** because the vendor moved its downloads. Fix or delete that file.
- **GitHub retires a version of its actions.** A few times a year, Dependabot opens one pull request that
  updates them. Merge it if the tests pass.
- **GitHub retires Ubuntu 26.04**, probably around 2031. Change `ubuntu-26.04` to a newer version in both files
  in `.github/workflows/`.

Copies don't receive changes made to the template. If you want them, replace everything except `packages/`
with the template's current files.

## Common jobs

- **Stop publishing an app:** delete its file from `packages/`.
- **Withdraw a version:** delete its release, then run **update**. If the vendor still offers that version, it
  comes back, so delete the app's file instead.
- **Replace your key:** change the secret, delete the releases of your apps (not `apt`), and run **update**.
  Then run the commands on your website again on each computer.
