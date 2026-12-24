"""Version tags, build numbers and publishing. The same approach as in HandySteno.

prepare   on the main branch: next BUILD, its notes, commit, tag vX.Y.Z-build.NNNN, start the tagged run
validate  on a tag: the tag, the version, BUILD and the notes belong together
publish   on a tag: draft release, check what GitHub stored, then make it visible
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'BUILD'
NEXT = ROOT / 'docs' / 'releases' / 'next-build.md'
BRANCH = 'main'


def run(*command):
    subprocess.run(command, cwd=ROOT, check=True)


def output(*command):
    return subprocess.run(command, cwd=ROOT, check=True, capture_output=True, encoding='utf-8').stdout.strip()


def product():
    return re.fullmatch(r'(\d+\.\d+\.\d+)\s*', (ROOT / 'VERSION').read_text(encoding='ascii'))[1]


def number():
    return int(BUILD.read_text(encoding='ascii'))


def full_name(build):
    return f'{product()}-build.{build:04d}'


def notes_of(full):
    return NEXT.with_name(f'{full}.md')


def check_notes(path):
    text = path.read_text(encoding='utf-8') if path.exists() else ''
    if len(text.strip()) < 40 or not text.startswith('# ') or 'TODO' in text:
        raise SystemExit(f'{path.name}: write what has changed, with a heading and without TODO')
    return text


def prepare():
    if os.environ.get('GITHUB_REF') != f'refs/heads/{BRANCH}':
        raise SystemExit(f'Releases are prepared only from {BRANCH}')
    if output('git', 'rev-parse', 'HEAD') != output('git', 'rev-parse', f'origin/{BRANCH}'):
        raise SystemExit(f'{BRANCH} has moved on, start again')
    check_notes(NEXT)
    build = number() + 1
    full = full_name(build)
    if output('git', 'tag', '--list', f'v{full}') or notes_of(full).exists():
        raise SystemExit(f'{full} already exists. To repeat it, run the workflow on its tag')
    BUILD.write_text(f'{build:04d}\n', encoding='ascii')
    NEXT.rename(notes_of(full))
    run('git', 'config', 'user.name', 'github-actions[bot]')
    run('git', 'config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    run('git', 'add', '-A', '--', 'BUILD', 'docs/releases')
    run('git', 'commit', '-m', f'Prepare v{full}')
    run('git', 'tag', '-a', f'v{full}', '-m', f'Busy Eyebright {full}')
    run('git', 'push', '--atomic', 'origin', f'HEAD:{BRANCH}', f'refs/tags/v{full}')
    # A push made with the workflow's own token starts nothing, so the tagged run is started here.
    run('gh', 'workflow', 'run', 'release.yml', '--ref', f'v{full}')


def validate():
    build = number()
    full = full_name(build)
    if os.environ.get('GITHUB_REF') != f'refs/tags/v{full}' or build < 1:
        raise SystemExit(f'The tag does not match the version and BUILD, expected v{full}')
    run('git', 'merge-base', '--is-ancestor', 'HEAD', f'origin/{BRANCH}')
    older = [int(tag.rsplit('.', 1)[1]) for tag in output('git', 'tag', '--merged', 'HEAD', '--list', 'v*-build.*').split()
             if tag != f'v{full}']
    if older and build <= max(older):
        raise SystemExit('BUILD must be greater than in every earlier tag')
    check_notes(notes_of(full))
    return full


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(folder):
    full = validate()
    tag, notes = f'v{full}', notes_of(full)
    setup = folder / f'BusyEyebright-{full}-win-x64-setup.exe'
    sums = folder / 'SHA256SUMS.txt'
    sums.write_text(f'{digest(setup)}  {setup.name}\n', encoding='ascii')
    found = subprocess.run(('gh', 'release', 'view', tag, '--json', 'isDraft'), cwd=ROOT, capture_output=True, encoding='utf-8')
    if found.returncode == 0:
        if not json.loads(found.stdout)['isDraft']:
            raise SystemExit(f'{tag} is already published and will not be changed')
    elif 'release not found' in found.stderr.lower():
        run('gh', 'release', 'create', tag, '--verify-tag', '--draft', '--notes-file', str(notes),
            '--title', f'Busy Eyebright {product()} (сборка {number():04d})')
    else:
        raise SystemExit('GitHub did not answer about the release, nothing is published')
    run('gh', 'release', 'upload', tag, str(setup), str(sums), '--clobber')  # Only a draft can get here.
    with tempfile.TemporaryDirectory() as stored:
        run('gh', 'release', 'download', tag, '--dir', stored)
        files = {path.name: digest(path) for path in Path(stored).iterdir()}
    if files != {path.name: digest(path) for path in (setup, sums)}:
        raise SystemExit('GitHub stores something else, the draft stays hidden')
    run('gh', 'release', 'edit', tag, '--draft=false', '--latest')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=('prepare', 'validate', 'publish'))
    parser.add_argument('--folder', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    if args.action == 'publish':
        publish(args.folder.resolve())
    else:
        {'prepare': prepare, 'validate': validate}[args.action]()


if __name__ == '__main__':
    main()
