"""Apply the style files next to this script to Windhawk's styler mods (portable Windhawk install).

Each mod reads its settings from an ini file; this rewrites the [Settings] section from a JSON file
(its "mod" field names the mod) and bumps the change time, which makes the running mod reload at once.
With no argument both start-menu-style.json and taskbar-style.json are applied.
"""
import json
import os
from pathlib import Path
import sys
import time

START = 'windows-11-start-menu-styler'
WINDHAWK = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Windhawk'
MODS = WINDHAWK / 'AppData' / 'Engine' / 'Mods'

def flatten(style):
    """Windhawk stores lists as name[0], name[1] and nested entries as name[0].field."""
    settings = {'theme': style.get('theme', '')}
    if style.get('mod', START) == START:
        settings.update({'disableNewStartMenuLayout': style.get('layout', ''), 'webContentCustomJs': '',
                         'webContentStyles[0].target': '', 'webContentStyles[0].styles[0]': ''})
    for n, value in enumerate(style.get('constants', []) or ['']):
        settings[f'styleConstants[{n}]'] = value
    for n, value in enumerate(style.get('resources', []) or ['']):
        settings[f'themeResourceVariables[{n}]'] = value
    for n, (target, styles) in enumerate((style.get('styles') or {'': ['']}).items()):
        settings[f'controlStyles[{n}].target'] = target
        for k, line in enumerate(styles):
            settings[f'controlStyles[{n}].styles[{k}]'] = line
    return settings

def apply(source):
    style = json.loads(source.read_text(encoding='utf-8'))
    ini = MODS / f"{style.get('mod', START)}.ini"
    if not ini.exists():
        print(f"{source.name}: {style.get('mod', START)} is not installed in {WINDHAWK}; skipped.")
        return
    mod = []
    for line in ini.read_text(encoding='utf-16').splitlines():
        if line.strip() == '[Settings]':
            break
        if line.strip() and not line.startswith('SettingsChangeTime='):
            mod.append(line)
    mod.append(f'SettingsChangeTime={int(time.time()) & 0x7fffffff}')
    settings = [f'{key}={value}' for key, value in flatten(style).items()]
    ini.write_text('\n'.join(mod + ['', '[Settings]'] + settings + ['']), encoding='utf-16')
    print(f'Applied {source.name}: {len(style.get("styles", {}))} styled controls.')

def main():
    here = Path(__file__).parent
    for source in ([Path(sys.argv[1])] if len(sys.argv) > 1 else [here / 'start-menu-style.json', here / 'taskbar-style.json']):
        if source.exists():
            apply(source)

if __name__ == '__main__':
    main()
