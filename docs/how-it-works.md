# How it works

The **update** workflow runs every day, and whenever you change an app:

1. **Find.** Ask each vendor for its newest version, download it and check it.
2. **Try.** Install each new file in a clean Fedora or Debian container.
3. **Sign.** Sign what passed, store it under **Releases** and build the indexes that dnf and apt read.
4. **Check.** Let real dnf and apt read the finished repository and download every app from it.
5. **Go live.** Publish the indexes and this website.

Your signing key is only used in step 3, which never runs anything from a package.

## When something goes wrong

The run fails and GitHub emails you. Open the run to see why.

- **One app has a problem:** only that app is left out. The version you already publish stays, the other
  apps carry on, and the next run tries again.
- **The finished repository has a problem:** nothing goes live, and everything stays as it was.

## What you are trusting

- Every file must match the checksum the vendor publishes, and really be the package it claims to
  be. If the vendor signs its RPM, that signature can be checked as well. You can choose to allow an app
  whose vendor gives no checksum; its releases then say it was not checked.
- If a vendor changes a file after releasing it, you get an error and your copy stays as it was.
- Your key signs the RPMs and both indexes, so dnf and apt refuse anything altered later.
- **It cannot tell if the vendor itself was hacked.** You would get what the vendor published.
- **Updates go out without asking you.** [Settings](settings.md) shows how to approve each one. The run
  summary lists the commands each package runs when it is installed.
- Anyone who gets into your GitHub account can publish to your computers. Use two-factor sign-in.
