"""Compile and register one Windhawk mod in a portable install, the way Windhawk's own UI does."""
import os, random, re, shutil, subprocess, sys, time
from pathlib import Path

WH = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Windhawk'
source_path = Path(sys.argv[1])
source = source_path.read_text(encoding='utf-8')
head = source[:source.index('==/WindhawkMod==')]
field = lambda name: [m.strip() for m in re.findall(rf'^// @{name}\s+(.*)$', head, re.M)]
mod_id, version = field('id')[0], field('version')[0]
options = ' '.join(field('compilerOptions')).split()
engine = next((WH / 'Engine').iterdir())
mods = WH / 'AppData' / 'Engine' / 'Mods'
out_dir = mods / '64'
out_dir.mkdir(parents=True, exist_ok=True)
libs = WH / 'Compiler' / 'x86_64-w64-mingw32' / 'bin'
for name, target in (('libc++.dll', 'libc++.whl'), ('libunwind.dll', 'libunwind.whl'), ('windhawk-mod-shim.dll', 'windhawk-mod-shim.dll')):
    if not (out_dir / target).exists():
        shutil.copy2(libs / name, out_dir / target)
library = f'{mod_id}_{version}_{random.randint(100000, 999999)}.dll'
command = [str(WH / 'Compiler' / 'bin' / 'clang++.exe'), '-std=c++23', '-O2', '-shared', '-DUNICODE', '-D_UNICODE',
           '-DWINVER=0x0A00', '-D_WIN32_WINNT=0x0A00', '-D_WIN32_IE=0x0A00', '-DNTDDI_VERSION=0x0A000008',
           '-D__USE_MINGW_ANSI_STDIO=0', '-DWH_MOD', f'-DWH_MOD_ID=L"{mod_id}"', f'-DWH_MOD_VERSION=L"{version}"',
           str(engine / '64' / 'windhawk.lib'), '-x', 'c++', '-', '-include', 'windhawk_api.h',
           '-target', 'x86_64-w64-mingw32', '-Wl,--export-all-symbols', '-o', str(out_dir / library), *options]
started = time.time()
result = subprocess.run(command, input=source.encode('utf-8'), cwd=WH / 'Compiler', capture_output=True)
print('compile exit', result.returncode, f'{time.time()-started:.0f}s', result.stderr.decode('utf-8', 'replace')[-1500:])
if result.returncode:
    sys.exit(1)
sources = WH / 'AppData' / 'ModsSource'
sources.mkdir(parents=True, exist_ok=True)
shutil.copy2(source_path, sources / f'{mod_id}.wh.cpp')
ini = mods / f'{mod_id}.ini'
old = [p for p in out_dir.glob(f'{mod_id}_*.dll') if p.name != library]
lines = ['[Mod]', f'LibraryFileName={library}', 'Disabled=0', 'LoggingEnabled=0', 'DebugLoggingEnabled=0',
         'Include=' + '|'.join(field('include')), 'Exclude=' + '|'.join(field('exclude')), 'IncludeCustom=', 'ExcludeCustom=',
         'IncludeExcludeCustomOnly=0', 'PatternsMatchCriticalSystemProcesses=0', 'Architecture=' + '|'.join(field('architecture')),
         f'Version={version}', f'SettingsChangeTime={int(time.time()) & 0x7fffffff}', '', '[Settings]', '']
ini.write_text('\n'.join(lines), encoding='utf-16')
for path in old:
    try:
        path.unlink()
    except OSError:
        pass
print('installed', mod_id, version, library, (out_dir / library).stat().st_size)

