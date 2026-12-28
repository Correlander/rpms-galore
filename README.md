# Your own dnf and apt repository

Some Linux apps are only offered as an `.rpm` or `.deb` download, so they never update with the rest of
your system. This template fixes that. Every day it checks for new versions, tests them, signs them and
adds them to a repository you own. It runs on GitHub for free.

It comes with Proton Mail and Proton Pass. [Add any other app](docs/adding-a-package.md) with one small file.

**[Make your own](docs/setup.md)** (about ten minutes)

- [Adding an app](docs/adding-a-package.md)
- [How it works](docs/how-it-works.md): what it checks, what to do when it fails, and upkeep

Your copy is yours. It doesn't depend on this repository, and there is no support.

Only 64-bit Intel/AMD packages work. Check an app's license before you publish it, because you are
redistributing it.
