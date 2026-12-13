"""Mirror public, signed Android builds. Never replace a published release."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SOURCE = 'Hconk/Watapztrs-release'
DEST = 'Talkveo/Talkveo-releases'
CERT = '0660184e19b2b1ec793339402ebe613c2be2e8fb5f9d300d67608bf6c068b651'
PACKAGE = 'io.github.openparalleluniverse.chatbridge'


def run(*args):
    return subprocess.check_output(args, text=True, timeout=300)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def releases(repo):
    pages = json.loads(run('gh', 'api', '--paginate', '--slurp',
                           f'repos/{repo}/releases?per_page=100'))
    return {r['tag_name']: r for page in pages for r in page
            if not r['prerelease'] and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', r['tag_name'])}


def digests(release):
    return {item['name']: item['digest'] for item in release['assets']}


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


def copy_release(tag, release, existing, latest, work):
    version = tag[1:]
    files = digests(release)
    # The original single-file checksum stays accessible for existing v1.3.9 links.
    extras = {'SHA256SUMS.original'} if tag == 'v1.3.9' else set()
    names = set(files) - {'SHA256SUMS'} - extras
    check(names and names <= {f'Talkveo-{version}.apk', f'Watapztrs-{version}.apk',
                              'chatbridge-universal.apk'} and 'SHA256SUMS' in files, 'Unexpected files')
    check(len({files[n] for n in names}) == 1, 'APK aliases differ')
    if f'Talkveo-{version}.apk' in names:
        check(f'Watapztrs-{version}.apk' in names, 'Missing legacy update alias')
    if existing and not existing['draft']:
        check(digests(existing) == files, 'Published asset mismatch')
        return
    run('gh', 'release', 'download', tag, '-R', SOURCE, '-D', work)
    for name, expected in files.items():
        with (work / name).open('rb') as fp:
            check('sha256:' + hashlib.file_digest(fp, 'sha256').hexdigest() == expected, 'Bad digest')
    sums = (work / 'SHA256SUMS').read_text().splitlines()
    check(sorted(sums) == sorted(files[n][7:] + '  ' + n for n in names), 'Bad SHA256SUMS')
    verify(work / sorted(names)[0], version)
    notes = work / 'notes.md'
    notes.write_text(release['body'] or '')
    if not existing:
        run('gh', 'release', 'create', tag, '-R', DEST, '--draft', '--title', tag, '--notes-file', notes)
    else:
        check(set(digests(existing)) <= set(files), 'Unexpected draft assets')
    run('gh', 'release', 'upload', tag, '-R', DEST, '--clobber', *(work / n for n in files))
    draft = releases(DEST)[tag]
    check(draft['draft'] and digests(draft) == files, 'Upload verification failed')
    run('gh', 'release', 'edit', tag, '-R', DEST, '--draft=false',
        '--latest=' + str(latest).lower(), '--notes-file', notes)


if __name__ == '__main__':
    source = releases(SOURCE)
    destination = releases(DEST)
    latest = run('gh', 'api', f'repos/{SOURCE}/releases/latest', '--jq', '.tag_name').strip()
    check(latest in source, 'Unrecognized latest release')
    def version(tag):
        return tuple(map(int, tag[1:].split('.')))
    check(all(version(t) <= version(latest) or r['draft'] for t, r in destination.items()),
          'Refusing downgrade')
    errors = []
    for tag in sorted(source, key=version, reverse=True):
        if source[tag]['draft']:
            continue
        print(tag, flush=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                copy_release(tag, source[tag], destination.get(tag), tag == latest, Path(tmp))
        except (ValueError, subprocess.SubprocessError, OSError, KeyError) as exc:
            print(tag, str(exc)[:200], flush=True)
            errors.append(tag)
    check(not errors, f'Failed: {errors}')
    check(run('gh', 'api', f'repos/{DEST}/releases/latest', '--jq', '.tag_name').strip() == latest,
          'Latest channel mismatch')
