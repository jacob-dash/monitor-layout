MESSENGER DOCK

Run MessengerDock.exe, or Start Messenger Dock.cmd in the Pepsi folder.
The app brings your installed Discord and Telegram desktop clients into a
single window with Discord/Telegram tabs and one taskbar button. Your existing sessions,
messages, calls and app settings stay in the original clients.

The Phone tab connects to the registered Phone app for iPhone calls,
texts and contacts. While docked it has no separate taskbar or Alt+Tab entry.
Switch tabs or close the Phone tab to keep using the dock during a call.
Use + > Reopen Phone to bring back a closed phone tab. Exiting the dock
restores the standalone phone window. MessengerDock.exe --select phone
opens the phone tab directly.

The Passwords tab is a built-in local password manager. Create your master
password there (at least 12 characters); do not enter it in chat. Add logins with
name, username, password, website and notes, search them, edit or delete them,
and generate 24-character passwords. All database fields are encrypted using
the official KeePass engine, KDBX format and Argon2id (64 MiB, 3 iterations).
Passwords are hidden until you choose Show. Copied values clear after 30 seconds
if the clipboard is unchanged, and opt out of Windows clipboard history/sync.
The vault locks when you leave its tab, minimize the dock, lock Windows or leave
it idle for 1 hour. Save edits before leaving; locking clears unsaved fields.
No vault is created until you set a master password. Your existing Notepad list
is not read or imported. Move entries using Add login; no browser autofill or
cloud synchronization is provided.

The vault is %LOCALAPPDATA%\MessengerDock\Passwords.kdbx; each save keeps the
previous encrypted version as Passwords.kdbx.bak. Backup exports an encrypted
KDBX copy you can also open in KeePass. Keep a backup somewhere safe. The master
password cannot be recovered or reset without unlocking. Master password changes
affect the current vault; older backups retain their original master password.
The custom interface has not received an independent security audit. The
underlying KeePass engine is bundled under its included GPL license; see
KeePass-NOTICE.txt and KeePass-LICENSE.txt. KeePass.exe is used as a library and
does not run as a separate application.

The compact 32-pixel title bar combines individual client tabs, back/forward,
and one set of window controls. Tab widths fit account names such as
Discord - Personal, and keep their size when switching clients. Each additional
Discord client has its own named tab. A tab-list button appears when tabs exceed
the available width; choosing a tab brings it into view.
Switching apps keeps the same content area and window bounds.
Drag empty header space to move the container, or drag to a screen edge or corner
for Windows Snap. Double-click the header to maximize or restore. The title-bar right-click
menu also offers four explicit corner snaps. Resize from the window edges.

Click a tab's x, middle-click it, or right-click and choose Close tab to close
that client. Closed tabs stay closed across restarts; use + to reopen one with
its saved name and login. Closing a tab uses the client's normal close behavior.
Right-click a Discord tab and choose Rename Discord tab to set its name.
The tab and taskbar window title show Discord - <name>. Names are remembered.
Click + and choose New Discord account to add an isolated regular desktop
client. Closed isolated accounts appear below it as Reopen actions. Legacy
Discord/PTB/Canary installations are omitted from the menu; their account data
is preserved. Closed Telegram and Passwords tabs can also be reopened here.

Drag a tab left or right to rearrange it. The order is remembered across restarts,
and keyboard shortcuts follow the new order. Drag toward the ends of the tab strip
to reach tabs that are scrolled out of view.
Click a tab to switch. Ctrl+Tab selects the next open tab; Ctrl+Shift+Tab
selects the previous one. Ctrl+1 through Ctrl+9 select tabs in their visible
left-to-right order, skipping closed tabs. Shortcuts apply only while the
dock or one of its clients is active.
Both clients keep running while you switch tabs.
Right-click the title bar or a tab for corner snapping, tab actions and Connect
when a client is disconnected. There is no Open separately action.
Closing Messenger Dock returns both clients to their previous window positions
and minimized/maximized states. It does not quit either messaging client.
Minimize Messenger Dock to keep both clients in the container.
Window position, size and selected tab are remembered for the next launch.

Discord is embedded as a native child of the container so Windows clips its
graphics surface at the outer edges. Telegram remains a borderless owned window.
The shared header covers each client's native title, with no decorative padding.
Both clients retain their native keyboard and IME input. It is not a web client and does not require a second login. Native apps
were not designed for docking, so detached calls, media viewers, permission dialogs
and other popup windows may still appear separately. App tray icons remain.
Both clients and the container must run at the same privilege level.
If an app closes or updates, select its tab and choose Connect from the title-bar right-click menu to attach it again.
The host tries connecting for 35 seconds, then allows another attempt.

App data is in %LOCALAPPDATA%\MessengerDock. A recovery helper tries to return
surviving embedded windows if the host exits unexpectedly. You can also run
MessengerDock.exe --recover after the host is closed. If a client window was
destroyed by an unexpected crash, reopen that desktop client normally.

This app does not alter your saved Pepsi monitor layout or add itself to startup.
To rebuild from source, run build.ps1 in PowerShell. It uses the Windows .NET
Framework compiler. The built-in Passwords tab uses the bundled official KeePass
engine; see KeePass-NOTICE.txt and KeePass-LICENSE.txt for provenance and licensing.

The dock never schedules background focus handoffs. Idle client restores do not
activate the client, so selections in other applications retain mouse capture.
Developer checks: run check.ps1. InputChecks exercises real native editor focus,
selection and mouse capture on a separate Windows desktop without user input.


Passwords: organization and local health
--------------------------------------
Use the star in a login's heading to mark it as a favorite. Add comma-separated
tags in the Tags field. Save commits favorites, tags, and login edits
together. Favorites and tags are protected fields inside the encrypted KDBX file;
existing logins keep working without conversion. Changing views or searching does
not discard unsaved edits. Use Favorites, All tags, and the search field to narrow
the list; the sort icon switches between name and recently updated order.

Password health reviews saved entries on this device for missing passwords,
password reuse, and weak passwords using the KeePass strength estimator. It is
not an online breach check or a guarantee of safety. Changing a password in the
vault does not change the password on the website; update the website too.
Nothing is sent to an online service for these checks. Browser autofill, passkeys,
sync, secure sharing, and online breach monitoring are not currently implemented.

Passwords: SSH keys
-------------------
SSH keys in the sidebar keeps OpenSSH key pairs, one pair per entry. Use + there,
then Import key files and pick your private key (id_ed25519); its .pub next to it
is picked up automatically. Or just drag key files, or your whole .ssh folder, onto the
Passwords tab: each pair is saved right away and duplicates are skipped. You can also paste a private key, or Generate new key
with Windows OpenSSH (Ed25519, or RSA 4096 for older servers). The editor shows the
key type, SHA256 fingerprint and comment, rebuilds a missing public key from the
private key, and refuses a public key from a different pair. The key passphrase
is stored as the entry password. Save to .ssh folder writes the pair back out,
with a private-key file only your Windows account can read, as OpenSSH requires.
Keys are protected attachments inside the encrypted KDBX file, named like the
files on disk, so KeePassXC can read them too. Importing doesn't remove the files
in your .ssh folder; delete them yourself if the vault should be the only copy.

DISCORD PHOENIX + SUNBIRD
Every Discord tab runs Discord Phoenix, Discord's native (Rust) desktop client,
with the Sunbird plugin layer (https://sunbird.tools) loaded into it. Phoenix is
an unreleased alpha and Sunbird is unofficial; neither is approved by Discord.
Install: Phoenix's files go in %LOCALAPPDATA%/DiscordPhoenix/app (Sunbird's
Updater tab, or Discord's pinned package from web/discord.json in the Sunbird
repo, checked against its SHA-256). Run Sunbird's launcher once; it installs
itself to %LOCALAPPDATA%/Sunbird with phoenix.dll. Defender's ML scan may
quarantine the unsigned launcher (it injects phoenix.dll); an exclusion for
that folder keeps it.
A tab without its own account runs that install through sunbird.exe, which
also keeps Sunbird up to date. Every other account gets a hard-linked copy of
the app folder (no extra disk) and its own data folder in
%LOCALAPPDATA%/MessengerDock/PhoenixAccounts/<account-id>, started with
--multi-instance --no-tray. Sunbird's launcher recognises a running Discord by
its exact path, which is why each account needs its own copy. The copy is
refreshed from the main install whenever that account is stopped.
Released Sunbird launchers up to 0.8.0 always start the main install, so
accounts start through a launcher built from Sunbird's source (commit aa9c5bc
or later) at %LOCALAPPDATA%/Sunbird/dock/phoenix-inject.exe
(cargo build --release -p phoenix-inject). Once the official sunbird.exe reads
SUNBIRD_DISCORD, the dock uses it instead, without any change.
Logins: Phoenix keeps tokens in the Windows credential store, one per Discord
user id, and each data folder reopens the account it last used. A new account
tab may open on an account that is already signed in on this PC: use Phoenix's
Add account (or switch account) there, not Log out, which would also sign that
account out of the other tabs. Each account shows Sunbird's welcome once; leave
"Start Sunbird on login" off, since the dock starts Discord.
A Sunbird restart (an update, or Ctrl+R) starts the account again without
--no-tray, so it shows a tray icon until its next start from the dock.
Colours and DM list: every Discord tab uses T3 Code's NewsMap palette and hides
the Nitro, Shop and Quests rows. phoenix-theme/ next to the dock holds the
theme (t3-newsmap.theme.css), Sunbird plugins (desktop-themes.wasm, which
themes need, and no-ads.wasm, which hides those rows; the Gift button is left
alone) and plugins.json, the plugins to turn on and their settings. Plugins
come from https://assets.sunbird.tools/plugins/<name>.wasm; check each CRC
against https://sunbird.tools/version.json. They are not kept in git. On each
launch the dock copies the theme and plugins into that tab's Sunbird home
(themes/, plugins/), writes themes.json if missing, and adds each plugin from
plugins.json to the home's plugins.json once (dock-plugins.txt records it).
Another theme, or a plugin turned off in Sunbird, stays that way; edits to the
theme file reach every tab on its next start.

ISOLATED DISCORD ACCOUNTS
Choose + > New Discord account to create another full regular desktop
Discord client. Each has a unique persistent data directory under
%LOCALAPPDATA%\MessengerDock\DiscordAccounts\<account-id>\discord.
Sign into each fresh account in Discord; existing logins are never copied.
All isolated accounts launch the newest installed regular Discord version with
--multi-instance, --user-data-dir, and DISCORD_USER_DATA_DIR. Vencord settings,
when present, also get their own per-account folder. No client
files are modified. Account identity and process start time prevent attaching a
tab to another account, including after a normal dock restart. Rename, reorder,
close, and reopen these tabs as usual; closing keeps the saved account data.
There is no fixed account-count limit, but each desktop client uses RAM/CPU.
Existing native Discord/PTB/Canary tabs remain available. Isolated accounts use
the regular client and fresh settings; old installations can have different
themes, zoom, or layouts. Global Discord shortcuts/overlays may still compete
between desktop instances, and future Discord changes can affect these flags.

POLISH AND RECOVERY CONTROLS
+ > Manage accounts now contains isolated account search, rename, ordering,
pins, accent colors and startup mode. Title-bar App settings controls optional
Windows startup and tray behavior. Both tray options default off.
Connection failures offer Retry and Restart account instead of an empty page.
Vault options configure inactivity locking and exported-backup reminders; the
history icon opens searchable read-only versions and clears them on lock.
See README.md for details.

MAIL TAB
The Mail tab hosts Mailspring, a desktop email client that stays signed in.
Run install-mail.ps1 once to install Mailspring and the matching dark theme
from the mailspring-theme folder. Only the main inbox window is docked;
compose pop-outs and account setup stay ordinary windows. If Mailspring is
still showing account setup, finish it there and the tab picks up the inbox.

DISCORD ISOLATION
The MessengerIsolation Vencord plugin (vencord/isolation, installed by
install-sidebar.ps1) keeps each Discord client inside its window: no global
hotkeys or push to talk, no game detection, and the in-game overlay is off.
Shortcuts that work while Discord is focused are unaffected.

SITE TABS (Noosphere, Orbisphere, VPN, Relays)
These tabs show the real noo/orbi/vpn/relays.spherein.space pages inside the
dock (Microsoft Edge WebView2, its own profile in %LOCALAPPDATA%\MessengerDock\WebView).
Sign in once with your security key; the session is kept like a browser's.
A page starts the first time its tab is opened; all four share one browser
process. Back/forward work on these tabs; right-click a tab for Reload page or
Open in browser. Closing a tab frees its page. Links to other sites open in
your default browser. MessengerDock.exe --select noo|orbi|vpn|relays opens one.
The WebView2 SDK files (Microsoft.Web.WebView2.*.dll, WebView2Loader.dll) must
sit beside MessengerDock.exe; they are signed Microsoft files, not in git.
