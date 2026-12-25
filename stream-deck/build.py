"""Makes the Stream Deck plugin's pictures and manifest from the list below: python stream-deck/build.py

Each key has a picture, and one more ("-on") for while its panel is up or its cover is over it. Glyphs are from
Segoe Fluent Icons, colours from the warm palette the panels share. Needs Pillow. install.ps1 runs it.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PLUGIN = Path(__file__).resolve().parent / 'plugin'
IMAGES = PLUGIN / 'img'
PANEL, PANEL_UP, INK, MUTED, ACCENT, DARK, LIVE = '#22211e', '#2a2926', '#ece8e1', '#b8b2a8', '#d97757', '#1b1a18', '#c4473a'
FONTS = 'C:/Windows/Fonts/'

# action: (name in the app, label on the key, glyph, label while on, glyph while on, what it does)
KEYS = {
    'hide.all': ('Hide every monitor', 'Hide all', 0xED1A, 'Show all', 0xE7B3, 'Black out every monitor'),
    'hide.panels': ('Hide the dock, then the wall', 'Hide dock', 0xE8F2, None, None, 'Black out Messenger Dock, then the Market Wall too, then show both'),
    'sys.load': ('Processor and graphics card', 'CPU / GPU', 0xE950, None, None, 'How busy the processor and the graphics card are. Press: Task Manager'),
    'sys.memory': ('Memory and video memory', 'RAM / VRAM', 0xE964, None, None, 'How much memory and video memory is in use. Press: Task Manager'),
    'hide.dock': ('Hide Messenger Dock', 'Hide dock', 0xE8F2, 'Show dock', 0xE8F2, 'Black out Messenger Dock'),
    'hide.market': ('Hide Market Wall', 'Hide wall', 0xE9D2, 'Show wall', 0xE9D2, 'Black out the Market Wall'),
    'hide.streams': ('Hide Stream Wall', 'Hide streams', 0xE7F4, 'Show streams', 0xE7F4, 'Black out the Stream Wall'),
    'wall.wall': ('Charts', 'Charts', 0xE9D2, 'Charts', 0xE9D2, 'Market Wall: the charts'),
    'wall.nova': ('Nova', 'Nova', 0xE99A, 'Nova', 0xE99A, 'Market Wall: Nova'),
    'wall.music': ('Music', 'Music', 0xEC4F, 'Music', 0xEC4F, 'Market Wall: the music player'),
    'wall.site': ('CRM', 'CRM', 0xE717, 'CRM', 0xE717, 'Market Wall: its site button'),
    'wall.obs': ('OBS', 'OBS', 0xE714, 'OBS', 0xE714, 'Market Wall: OBS'),
    'wall.exodus': ('Exodus', 'Exodus', 0xE8C7, 'Exodus', 0xE8C7, 'Market Wall: Exodus'),
    'wall.status': ('Status', 'Status', 0xE9D9, 'Status', 0xE9D9, 'Market Wall: the status page'),
    'wall.full': ('Whole wall or charts only', 'FULL', 0xE740, 'WINDOWED', 0xE73F, "Market Wall: a view or a video takes the whole wall, or only the charts' place"),
    'wall.next': ('Swap the Market Wall', 'Wall off', 0xE895, None, None, 'Market Wall: go on to its next view'),
    'nova.mic': ("Nova's microphone", 'Nova muted', 0xF781, 'Nova mic on', 0xE720, "Switch Nova's microphone on or off"),
    'news': ('NewsMap', 'News', 0xE909, None, None, 'NewsMap: swap between the map and the anime calendar'),
    'dock.next': ('Next Messenger Dock tab', 'Dock', 0xE8F2, None, None, 'Messenger Dock: go on to its next open tab'),
    'dock.flip': ('T3 Code and back', 'T3 Code', 0xE943, None, None, 'Messenger Dock: T3 Code, or from there the tab before it'),
    'dock.discord': ('Discord', 'Discord', 0xE8BD, 'Discord', 0xE8BD, 'Messenger Dock: Discord'),
    'dock.t3': ('T3 Code', 'T3 Code', 0xE943, 'T3 Code', 0xE943, 'Messenger Dock: T3 Code'),
    'dock.telegram': ('Telegram', 'Telegram', 0xE724, 'Telegram', 0xE724, 'Messenger Dock: Telegram'),
    'dock.mail': ('Mail', 'Mail', 0xE715, 'Mail', 0xE715, 'Messenger Dock: Mail'),
    'dock.phone': ('Phone', 'Phone', 0xE8EA, 'Phone', 0xE8EA, 'Messenger Dock: Phone'),
    'dock.donut': ('Donut', 'Donut', 0xEA3A, 'Donut', 0xEA3A, 'Messenger Dock: Donut'),
    'dock.noo': ('Noosphere', 'Noosphere', 0xE909, 'Noosphere', 0xE909, 'Messenger Dock: Noosphere'),
    'dock.orbi': ('Orbisphere', 'Orbi', 0xE7FC, 'Orbi', 0xE7FC, 'Messenger Dock: Orbisphere'),
    'dock.vpn': ('VPN', 'VPN', 0xE705, 'VPN', 0xE705, 'Messenger Dock: VPN'),
    'dock.relays': ('Relays', 'Relays', 0xEC05, 'Relays', 0xEC05, 'Messenger Dock: Relays'),
}
# action: (name in the app, glyph, turn, press, touch)
DIALS = {
    'volume': ('Volume', 'volume', 'Volume', 'Mute', 'Mute'),
    'claude': ("Claude's weekly limits", 'claude', 'When they reset', 'When they reset', 'When they reset'),
    'media': ('Video or music', 'music', "The video's volume, or the next or previous song", 'Play or pause', 'Play or pause'),
    'nova': ("Nova's microphone", 'mic', 'On or off', 'On or off', 'On or off'),
}
LAYOUTS = {'media': 'media', 'claude': 'claude'}  # layouts/*.json; the others share dial.json
DIAL_GLYPHS = {'claude': 0xE9D9, 'volume': 0xE767, 'muted': 0xE74F, 'music': 0xEC4F, 'paused': 0xE769, 'video': 0xE714, 'mic': 0xE720, 'mic-off': 0xF781}


def glyph(draw, at, size, code, fill):
    draw.text(at, chr(code), font=ImageFont.truetype(FONTS + 'SegoeIcons.ttf', size), fill=fill, anchor='mm')


def key(name, label, code, back=PANEL, ink=INK, text=MUTED, swap=False):
    image = Image.new('RGB', (288, 288), back)
    draw = ImageDraw.Draw(image)
    glyph(draw, (144, 118), 112, code, ink)
    if swap:
        glyph(draw, (250, 38), 44, 0xE895, ACCENT if back == PANEL else ink)  # pressing goes on to the next one
    size = 40
    while (font := ImageFont.truetype(FONTS + 'seguisb.ttf', size)).getlength(label) > 256:
        size -= 1
    draw.text((144, 236), label, font=font, fill=text, anchor='mm')
    image.resize((144, 144), Image.LANCZOS).save(IMAGES / f'{name}.png', optimize=True)


def small(name, code, size, fill=INK):
    """A picture at one size and at twice that, as the app wants its own icons."""
    for scale, end in ((1, ''), (2, '@2x')):
        image = Image.new('RGBA', (size * scale * 4,) * 2, (0, 0, 0, 0))
        glyph(ImageDraw.Draw(image), (size * scale * 2,) * 2, round(size * scale * 3.4), code, fill)
        image.resize((size * scale,) * 2, Image.LANCZOS).save(IMAGES / f'{name}{end}.png', optimize=True)


def music_pictures():
    """What the media dial shows in place of a cover, and what lies over the cover while the song is paused."""
    for name, back, code, ink in (('cover-none', PANEL_UP, DIAL_GLYPHS['music'], ACCENT), ('cover-video', PANEL_UP, DIAL_GLYPHS['video'], ACCENT), ('cover-paused', (27, 26, 24, 165), DIAL_GLYPHS['paused'], INK)):
        image = Image.new('RGBA', (256, 256), back)
        glyph(ImageDraw.Draw(image), (128, 128), 112, code, ink)
        image.resize((64, 64), Image.LANCZOS).save(IMAGES / f'{name}.png', optimize=True)


def main():
    IMAGES.mkdir(parents=True, exist_ok=True)
    for old in IMAGES.glob('*.png'):
        old.unlink()
    actions = []
    prefix = 'space.spherein.pepsi.'
    for name, (title, label, code, on_label, on_code, tip) in KEYS.items():
        key(name, label, code, swap=name in ('news', 'dock.next'))
        if on_label:
            key(name + '-on', on_label, on_code, ACCENT, DARK, DARK)
        small('list-' + name, code, 20)
        actions.append(dict(UUID=prefix + name, Name=title, Tooltip=tip, Icon=f'img/list-{name}', Controllers=['Keypad'],
                            States=[dict(Image=f'img/{name}', ShowTitle=False)], UserTitleEnabled=False, DisableAutomaticStates=True))
    # The panels key reads what a press does, and is lit while something is covered.
    key('hide.panels', 'Hide dock', 0xE8F2, swap=True)
    key('hide.panels-dock', 'Hide dock', 0xE8F2, ACCENT, DARK, DARK, swap=True)
    key('hide.panels-wall', 'Hide wall', 0xE9D2, ACCENT, DARK, DARK, swap=True)
    key('hide.panels-show', 'Show both', 0xE7B3, ACCENT, DARK, DARK, swap=True)
    for name in ('wall', 'nova', 'status', 'obs', 'site', 'music', 'exodus'):  # the swap key, by what is up
        key('next.' + name, KEYS['wall.' + name][1], KEYS['wall.' + name][2], swap=True)
    for name in [name for name in KEYS if name.startswith('dock.') and name != 'dock.next']:  # the dock key, by the tab that is up
        key('next.' + name, KEYS[name][1], KEYS[name][2], swap=True)
    key('next.dock.passwords', 'Passwords', 0xE72E, swap=True)
    key('next.dock.notes', 'Notes', 0xE70B, swap=True)
    key('next.obs-live', 'OBS live', KEYS['wall.obs'][2], LIVE, '#ffffff', '#ffffff', swap=True)
    key('wall.obs-live', 'OBS live', KEYS['wall.obs'][2], LIVE, '#ffffff', '#ffffff')
    for name, code in DIAL_GLYPHS.items():
        small('dial-' + name, code, 32, ACCENT)
    for name, (title, icon, turn, press, touch) in DIALS.items():
        small('list-' + name, DIAL_GLYPHS[icon], 20)
        actions.append(dict(UUID=prefix + name, Name=title, Tooltip=turn, Icon=f'img/list-{name}', Controllers=['Encoder'],
                            States=[dict(Image=f'img/dial-{icon}')], UserTitleEnabled=False,
                            Encoder=dict(layout=f"layouts/{LAYOUTS.get(name, 'dial')}.json", Icon=f'img/dial-{icon}',
                                         TriggerDescription=dict(Rotate=turn, Push=press, Touch=touch))))
    music_pictures()
    small('plugin', 0xE9D2, 256, ACCENT)
    small('category', 0xE9D2, 28)
    manifest = dict(
        UUID='space.spherein.pepsi', Name='Pepsi', Author='jacob-dash', Version='1.0.0.0', SDKVersion=2,
        Description="This desktop's panels: Market Wall, Messenger Dock, NewsMap, Video Viewer, covers and volume.",
        Category='Pepsi', CategoryIcon='img/category', Icon='img/plugin', CodePath='stream_deck.exe',
        OS=[dict(Platform='windows', MinimumVersion='10')], Software=dict(MinimumVersion='6.9'), Actions=actions)
    (PLUGIN / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'{len(actions)} actions')


if __name__ == '__main__':
    main()
