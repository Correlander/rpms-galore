# Design and trust model

## Threats

| Threat | Response | What remains |
| --- | --- | --- |
| Corrupt or swapped download | SHA-512 match | Little |
| Vendor silently replaces a released file | Lock file; same version with a new hash halts | First sighting is trusted |
| Vendor server compromised | Vendor signature (Mail); cooldown and diff gates (Pass) | A careful attacker can still pass for Pass |
| Hostile JSON or redirect | HTTPS, host allowlist on every hop, size and schema checks | Parser bugs |
| Package takes over others | New `Obsoletes`, `Provides`, `Conflicts` need approval | Payload behaviour is not analysed |
| Pages content tampered with | Signed packages and signed metadata | Hiding updates by serving old, validly signed metadata |
| GitHub account or workflow compromised | 2FA, pinned actions, restricted secret | Full compromise can sign anything |

## Rules the code enforces

- Hash, signature and identity failures cannot be approved away.
- A `vendor-signed` package never falls back to re-signing.
- The signing job never installs or runs package content.
- A published file is never re-signed or replaced within a signing epoch.
- An empty or unreadable feed never empties the repository.

## Choices made while building

- **Testing the signed site is its own job.** The plan asked for an install test before
  deploying and also said the publish job must never run package contents. Separate jobs
  satisfy both.
- **Releases are drafts until Pages deploys**, so a failed run leaves nothing permanent.
- **Immutable releases are not switched on by setup.** Turn them on yourself if you want them.
  Bumping `signing_epoch` gives re-signed packages new tags, so the two work together.
- **Version comparison is in Python**, so selection and monitoring work without rpm.

## Not verified against real Proton packages

Header names, sizes, install scripts, whether Pass RPMs already carry a signature, how the Mail
signature verifies on each Fedora release, and how in-app update prompts behave. The first
check run answers most of these; read its output before merging.
