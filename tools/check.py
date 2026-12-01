"""Check the folder before a commit: every script compiles, nothing is imported and unused or used and
undefined, the tests pass, and the pages' scripts parse. Run  Check.cmd  or  python tools/check.py.
Touches nothing that is running. Exit code 0 when everything passed."""
import importlib.util
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
PYTHON = [path for folder in ('.', 'deskkit', 'tests', 'tools', 'start-menu') for path in sorted((ROOT / folder).glob('*.py'))]
SCRIPTS = [path for folder in ('market-wall', 'stream-wall', 'fill-browser-addon') for path in sorted((ROOT / folder).glob('*.js'))]


def step(name, ok, detail=''):
    print(f'{"ok    " if ok else "FAILED"} {name}' + (f'\n{detail.rstrip()}' if detail and not ok else ''))
    return ok


def run(*command):
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, errors='replace')
    return done.returncode == 0, done.stdout + done.stderr


def main():
    passed = []
    broken = []
    for path in PYTHON:
        try:
            py_compile.compile(str(path), doraise=True, cfile=str(ROOT / 'tools' / '__pycache__' / 'check.tmp'))
        except py_compile.PyCompileError as error:
            broken.append(str(error))
    passed.append(step(f'{len(PYTHON)} Python files compile', not broken, '\n'.join(broken)))

    if importlib.util.find_spec('pyflakes'):
        passed.append(step('lint (pyflakes)', *run(sys.executable, '-m', 'pyflakes', *map(str, PYTHON))))
    else:
        print('skip   lint: pyflakes is not installed (python -m pip install pyflakes)')

    passed.append(step('tests', *run(sys.executable, '-m', 'unittest', 'discover', 'tests')))

    node = shutil.which('node')
    if node:
        failures = [output for ok, output in (run(node, '--check', str(path)) for path in SCRIPTS) if not ok]
        passed.append(step(f'{len(SCRIPTS)} page scripts parse', not failures, '\n'.join(failures)))
        if run(node, '-e', "require.resolve('jsdom')")[0]:
            passed.append(step('Stream Wall player lifecycle', *run(node, str(ROOT / 'tools' / 'test_stream_wall.cjs'))))
        else:
            print('skip   Stream Wall player lifecycle: jsdom is not installed')
    else:
        print('skip   page scripts: node is not installed')

    cargo = shutil.which('cargo')
    if cargo:
        # The build folder stays out of this (OneDrive) folder, as in rust/build.ps1.
        target = os.environ.get('PEPSI_TARGET_DIR') or str(Path(os.environ.get('LOCALAPPDATA') or ROOT / 'rust') / 'PepsiHelpers' / 'target')
        passed.append(step('native helpers build and pass their tests', *run(
            cargo, 'test', '--release', '--manifest-path', str(ROOT / 'rust' / 'Cargo.toml'), '--target-dir', target)))
    else:
        print('skip   native helpers: cargo is not installed')

    print('All checks passed.' if all(passed) else 'Something failed; see above.')
    return 0 if all(passed) else 1


if __name__ == '__main__':
    sys.exit(main())
