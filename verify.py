"""Verify the public Talkveo release without write access."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

DEST = 'Talkveo/Talkveo-releases'
CERT = '0660184e19b2b1ec793339402ebe613c2be2e8fb5f9d300d67608bf6c068b651'
PACKAGE = 'io.github.openparalleluniverse.chatbridge'


def run(*args):
    return subprocess.check_output(args, text=True, timeout=300)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(apk, version):
    tools = Path(os.environ['ANDROID_HOME']) / 'build-tools'
    sdk = tools / '35.0.0'
    result = run(sdk / 'apksigner', 'verify', '--print-certs', apk)
    print([line for line in result.splitlines() if 'SHA-256 digest:' in line], flush=True)
    check(re.findall(r'^Signer #\d+ certificate SHA-256 digest: (\w+)$', result, re.M)
          == [CERT], 'Unexpected signing key')
    info = run(sdk / 'aapt', 'dump', 'badging', apk).splitlines()[0]
    check(f"name='{PACKAGE}'" in info and f"versionName='{version}'" in info, 'Wrong package/version')
    print(info.split(' platformBuild')[0], flush=True)


def verify_release(release, work):
    tag = release["tag_name"]
    check(re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", tag)
          and not release["draft"] and not release["prerelease"], "Not a stable release")
    name = f"Talkveo-{tag[1:]}.apk"
    hashes = {a["name"]: a["digest"] for a in release["assets"]}
    for asset in (name, "SHA256SUMS"):
        digest = hashlib.sha256((work / asset).read_bytes()).hexdigest()
        check(hashes.get(asset) == f"sha256:{digest}", "Wrong digest for " + asset)
    lines = (work / "SHA256SUMS").read_text().splitlines()
    check(hashes[name][7:] + "  " + name in lines, "Missing APK checksum")
    verify(work / name, tag[1:])


if __name__ == "__main__":
    latest = json.loads(run("gh", "api", f"repos/{DEST}/releases/latest"))
    with tempfile.TemporaryDirectory() as folder:
        run("gh", "release", "download", latest["tag_name"], "-R", DEST, "-D", folder,
            "-p", "Talkveo-*.apk", "-p", "SHA256SUMS")
        verify_release(latest, Path(folder))
