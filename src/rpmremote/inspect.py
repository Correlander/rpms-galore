"""Turn raw package metadata into a comparable snapshot and diff two snapshots."""
import difflib
import stat

SENSITIVE = (
    "/etc/", "/usr/lib/systemd/", "/usr/share/polkit-1/", "/usr/lib/polkit-1/",
    "/usr/lib/udev/", "/usr/share/dbus-1/system", "/usr/lib/tmpfiles.d/",
    "/usr/lib/sysusers.d/", "/usr/lib/modprobe.d/", "/usr/lib/modules-load.d/",
    "/usr/share/dnf5/", "/usr/lib/sysctl.d/", "/usr/lib/environment.d/",
    "/usr/lib64/security/", "/usr/share/pki/", "/usr/lib/rpm/",
)
NORMAL_ROOTS = ("/usr/", "/opt/")


def _normalise(text, version):
    return text.replace(version, "{version}")


def snapshot(raw, version):
    special, sensitive = [], []
    for mode_text, path in raw["files"]:
        mode = int(mode_text, 8)
        name = _normalise(path, version)
        if mode & (stat.S_ISUID | stat.S_ISGID):
            special.append(f"{mode & 0o7777:o} {name}")
        if mode & stat.S_IWOTH and not stat.S_ISLNK(mode):
            special.append(f"world-writable {name}")
        if path.startswith(SENSITIVE) or not path.startswith(NORMAL_ROOTS):
            sensitive.append(name)
    special += [f"caps {_normalise(path, version)} {caps}" for path, caps in raw["caps"]
                if caps.strip()]
    return {
        "scripts": _normalise(raw["scripts"], version),
        "special": sorted(special),
        "sensitive": sorted(sensitive),
        "provides": sorted({_normalise(p, version) for p in raw["provides"]}),
        "obsoletes": sorted(_normalise(p.strip(), version) for p in raw["obsoletes"]),
        "conflicts": sorted(_normalise(p.strip(), version) for p in raw["conflicts"]),
    }


def diff(old, new):
    """Human-readable reasons that need approval. Empty list means unchanged."""
    if old is None:
        return ["first version of this package: review everything"]
    findings = []
    if old["scripts"] != new["scripts"]:
        delta = difflib.unified_diff(old["scripts"].splitlines(), new["scripts"].splitlines(),
                                     "previous", "new", lineterm="")
        findings.append("install scripts or triggers changed:\n" + "\n".join(delta))
    for key in ("special", "sensitive", "provides", "obsoletes", "conflicts"):
        added = sorted(set(new[key]) - set(old[key]))
        removed = sorted(set(old[key]) - set(new[key]))
        if added or (removed and key in ("obsoletes", "conflicts")):
            findings.append(f"{key} changed: added {added}, removed {removed}")
    return findings


def summarise(snap):
    out = ["scripts:\n" + (snap["scripts"].strip() or "(none)")]
    for key in ("special", "sensitive", "obsoletes", "conflicts", "provides"):
        out.append(f"{key}: " + (", ".join(snap[key]) or "(none)"))
    return "\n".join(out)
