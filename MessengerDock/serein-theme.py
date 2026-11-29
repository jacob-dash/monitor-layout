"""Give Serein the Messenger Dock look.

    python serein-theme.py             first account (SereinData); run with Serein closed
    python serein-theme.py --template  only rebuild the template; safe while Serein runs

Writes the "Messenger Dock" theme, makes it the active theme, and keeps
Serein's own title strip, which the dock crops so only its tab bar shows. The template in
SereinTemplate is what the dock copies into each new account's data folder: the
same look and settings, with no account, messages or drafts in it.
Also writes dock.serein-extension beside this file, for Settings > Themes > Import.
"""
import hashlib, json, os, shutil, sqlite3, sys

ROOT = os.path.join(os.environ["LOCALAPPDATA"], "MessengerDock")
DATA = os.path.join(ROOT, "SereinData")
TEMPLATE = os.path.join(ROOT, "SereinTemplate")
ID = "messenger-dock-theme"

# The palette the dock, the vault and NewsMap share.
DARK = {
    "base": "#1B1A18", "sidebar": "#1F1E1B", "chat": "#22211E", "raised": "#2A2926",
    "hover": "#2E2C29", "selected": "#33312D", "border": "#33312D",
    "text_strong": "#F5F2EC", "text": "#ECE8E1", "muted": "#A39D92", "link": "#E58B6D",
    "accent": "#D97757", "accent_text": "#1B1A18",
    "positive": "#7FBF8F", "warning": "#D9A657", "danger": "#E06C6C",
    "mention_bg": "#493129", "mention_text": "#F2C4B3",
}
LIGHT = {
    "base": "#F3EFE8", "sidebar": "#ECE8E1", "chat": "#FAF8F4", "raised": "#FFFFFF",
    "hover": "#E4DFD6", "selected": "#D9D3C8", "border": "#CFC8BC",
    "text_strong": "#1B1A18", "text": "#33312D", "muted": "#6F695F", "link": "#B96348",
    "accent": "#B96348", "accent_text": "#FFFFFF",
    "positive": "#3F8F57", "warning": "#A9761F", "danger": "#C74549",
    "mention_bg": "#F4DDD3", "mention_text": "#8A3F28",
}
PACKAGE = {
    "manifest": {"api_version": 1, "id": ID, "name": "Messenger Dock", "version": "1.0.0",
                 "author": "Messenger Dock", "license": "MIT", "source": "", "kind": "theme"},
    "theme": {"dark": {"colors": DARK}, "light": {"colors": LIGHT},
              "style": {"widget_radius": 6, "window_radius": 0, "menu_radius": 8}},
}


def packed():
    return json.dumps(PACKAGE, indent=2).encode()


def write_theme(data):
    themes = os.path.join(data, "extensions", "themes")
    os.makedirs(os.path.join(themes, ID), exist_ok=True)
    stored = {"local_theme": True, "package": PACKAGE, "grants": [], "reviewed": False,
              "sha256": hashlib.sha256(packed()).hexdigest(), "download_bytes": len(packed())}
    with open(os.path.join(themes, ID, "package.json"), "w", encoding="utf-8") as file:
        json.dump(stored, file)
    with open(os.path.join(themes, "active.json"), "w", encoding="ascii") as file:
        file.write(ID)


def dock_settings(store):
    row = store.execute("SELECT value FROM app_preferences WHERE singleton=1").fetchone()
    if row is None:
        sys.exit("Open Serein once and close it, then run this again.")
    settings = json.loads(row[0])
    # Keep Serein's own 36 px strip: the dock crops it. Its native title bar
    # option makes Serein put the Windows caption back over the dock's tabs.
    settings["hide_title_bar"] = False
    settings["primary_color"] = None       # let the theme's accent show
    store.execute("UPDATE app_preferences SET value=? WHERE singleton=1", (json.dumps(settings),))
    # No tray icon: closing a tab then quits that account instead of leaving it hidden.
    store.execute("DELETE FROM minimize_to_tray")
    store.execute("INSERT INTO minimize_to_tray(singleton,enabled) VALUES(1,0)")
    store.commit()


def build_template(database):
    """A copy of the settings only: every other table is emptied."""
    if os.path.isdir(TEMPLATE):
        shutil.rmtree(TEMPLATE)
    os.makedirs(TEMPLATE)
    target = os.path.join(TEMPLATE, "client.sqlite3")
    source = sqlite3.connect("file:" + database.replace(os.sep, "/") + "?mode=ro", uri=True)
    store = sqlite3.connect(target)
    source.backup(store)
    source.close()
    tables = [name for (name,) in store.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        if table != "app_preferences":
            try:
                store.execute('DELETE FROM "%s"' % table)
            except sqlite3.OperationalError:
                pass  # a search index's shadow table; its parent was emptied
    dock_settings(store)
    store.execute("PRAGMA journal_mode=DELETE")
    store.execute("VACUUM")
    store.close()
    write_theme(TEMPLATE)


def main():
    database = os.path.join(DATA, "client.sqlite3")
    if not os.path.exists(database):
        sys.exit("Serein has not been started yet: " + database)
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "dock.serein-extension"), "wb") as file:
        file.write(packed())
    if "--template" not in sys.argv:
        write_theme(DATA)
        backup = database + ".before-dock-theme"
        if not os.path.exists(backup):
            shutil.copy2(database, backup)
        store = sqlite3.connect(database)
        dock_settings(store)
        store.close()
        print("Dock theme installed.")
    build_template(database)
    print("Template for new accounts written to " + TEMPLATE)


if __name__ == "__main__":
    main()
