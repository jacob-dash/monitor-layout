# Messenger Dock

A Windows desktop host for Discord, Telegram, email, iPhone calls and texts, and a local encrypted password vault, with reorderable tabs.

## Features

- Embed Discord Phoenix (Discord's native client, with the [Sunbird](https://sunbird.tools) plugin layer) and the Telegram desktop client.
- Read and send email in a **Mail** tab that hosts the Mailspring desktop client, which stays signed in.
- Add more Discord accounts, each with its own Phoenix copy and data folder.
- Rename, reorder, close, and reopen account tabs; switch with Ctrl+Tab or Ctrl+1 through Ctrl+9.
- Use native move, resize, maximize, and corner-snap actions.
- Manage encrypted logins with favorites, tags, search, password generation, and local password-health checks.
- Automatically lock the vault on tab changes, minimization, Windows lock, or inactivity.

## Build and run

Requires Windows 10/11 x64, .NET Framework 4.x with its framework C# compiler, and installed Discord/Telegram clients for those tabs. No Visual Studio solution or NuGet restore is needed.

```powershell
.\build.ps1
.\MessengerDock.exe
```

Or build once and use **Start Messenger Dock.cmd**. The generated MessengerDock.exe is excluded from Git; KeePass.exe and KeePassLibN.x64.dll are included runtime dependencies.

## Discord tabs (Phoenix + Sunbird)

Discord tabs run Discord Phoenix from `%LOCALAPPDATA%\DiscordPhoenix\app` with Sunbird's `phoenix.dll` loaded. Install both first: see the Phoenix section of [README.txt](README.txt). Phoenix is an unreleased alpha, and Sunbird is unofficial.

The tab without an account of its own runs the main install through `%LOCALAPPDATA%\Sunbird\sunbird.exe`, which also updates Sunbird. **+ > New Discord account** adds an account with a hard-linked copy of the app folder and its own data folder under `PhoenixAccounts/<account-id>`, started with `--multi-instance --no-tray`. A new account can open on an account that is already signed in on this PC. Switch it with Phoenix's **Add account**, not **Log out**; that data folder then reopens the new account. Each account takes about 150 to 250 MB.

Every Discord tab uses T3 Code's NewsMap colours and hides the Nitro, Shop and Quests rows in the DM list. On each launch the dock copies `phoenix-theme/t3-newsmap.theme.css` and Sunbird's `desktop-themes` and `no-ads` plugins into that tab's Sunbird home, and turns each plugin on once, as `phoenix-theme/plugins.json` says. A plugin turned off in Sunbird stays off. The plugin files are downloaded, not kept in git (see README.txt).

Tabs saved by the earlier Serein-based dock move over automatically. Each account tab keeps its name, colour and position, and signs in once in Phoenix.

## Phone tab

The **Phone** tab opens your iPhone calls, texts, and contacts. The dock attaches to an existing session or starts the registered Windows app. If the app is unavailable, run **Start Phone.cmd** from its folder and choose **Retry**.

While docked, Phone uses the dock's taskbar and Alt+Tab behavior. Switching tabs or closing the Phone tab keeps the phone session running. Choose **+ → Reopen Phone** to return. The Phone shortcut also selects its tab. Exiting Messenger Dock restores the standalone Phone window.

`MessengerDock.exe --select phone` opens Messenger Dock directly to the Phone tab. Existing shortcuts using `--select bluedial` also work.

## Mail tab

```powershell
.\install-mail.ps1
```

The script installs [Mailspring](https://getmailspring.com) per user through winget and adds the **Messenger Dock** theme from `mailspring-theme/`, which matches the dock palette. Rerun it after quitting Mailspring to reapply the theme. Until an account exists, Mailspring shows its own account-setup window; the Mail tab docks the inbox automatically once setup finishes. Compose pop-outs, account setup, and other secondary Mailspring windows stay ordinary windows. `MessengerDock.exe --select mail` switches to the tab. Mail accounts and messages live in `%APPDATA%\Mailspring`, managed by Mailspring.

## T3 Code tab

The **T3 Code** tab docks the installed T3 Code desktop app (`%LOCALAPPDATA%\Programs\t3code`). It attaches to a running T3 Code window or starts the app, and keeps watching so a restarted T3 Code docks again by itself. Exiting Messenger Dock gives T3 Code back its own window. `MessengerDock.exe --select t3` switches to the tab. `T3Enabled` set to `false` in `preferences.xml` removes the tab.

## Donut tab

The **Donut** tab docks Donut, the EVE fleet launcher (`donut.exe`, built in the donut.spherein.space project under `launcher-rs\target\release`). It attaches to a running Donut window (title `Donut`) or starts the app; until the old build is swapped out it also docks a running `sphere-launcher.exe` from the same folder (title `Sphere`), so it never starts a second launcher beside it. Donut's own `donut.spherein.space` site window is never docked. Closing the tab closes Donut's window, and Donut then keeps its hosts running in the background. `MessengerDock.exe --select donut` switches to the tab. `DonutEnabled` set to `false` in `preferences.xml` removes the tab.

## Notes tab

The **Notes** tab is a read-only view of the notes kept by a running NewsMap: titles on the left, the selected note on the right, most recently edited first. **Refresh** (or reselecting the tab) reloads the list. Notes are fetched from NewsMap's `GET /api/notes`; the dock never opens NewsMap's data files, and shows "NewsMap is not running" with a Retry button when nothing answers.

NewsMap serves notes only to a signed-in session, so the first use asks for the NewsMap password and its slide-the-piece puzzle. The password is sent to NewsMap and not stored; the resulting session is kept in `%LOCALAPPDATA%\MessengerDock\newsmap-session.bin`, encrypted for the current Windows account, and is discarded when NewsMap stops accepting it. Password sign-in must be enabled in NewsMap; OAuth-only setups are not supported.

`preferences.xml` holds `NotesUrl` (NewsMap's own listener, default `http://127.0.0.1:3001`, which is its `PORT`, not a gateway in front of it) and `NotesHost` (the host and port of NewsMap's `PUBLIC_URL`, default `localhost:3000`). `NotesEnabled` set to `false` removes the tab.

## Checks

```powershell
.\check.ps1
```

The suite covers tab order and account isolation, synthetic vault operations, and native focus/layout scenarios. Native input checks run on a private desktop and do not interact with existing Discord/Telegram sessions. Vault checks use synthetic data and a temporary test vault.

## Local data

Fresh isolated accounts use Discord's normal desktop startup route. Existing account directories and their settings are never overwritten by initialization. Discord controls sign-in and any browser handoff or verification it requires.

Runtime data stays under `%LOCALAPPDATA%\MessengerDock`, outside this repository:

- `Passwords.kdbx`: encrypted KeePass database; `.bak` holds the prior encrypted version.
- `PhoenixAccounts/<account-id>`: a Discord account's Phoenix app copy (`app`) and data (`data`).
- `DiscordAccounts/<account-id>`: isolated Electron Discord and optional Vencord data (older tabs).
- `preferences.xml`, `recovery.xml`, and diagnostic logs.

Do not commit or share account data folders, vaults, recovery keys, or personal screenshots. The `.gitignore` excludes common local data and generated outputs. Forgotten vault master passwords cannot be recovered. The vault has not had an independent security audit. Browser autofill, cloud sync, sharing, and online breach monitoring are not implemented.

## Third-party dependencies

KeePass 2.62 is used unmodified for KDBX encryption and is licensed under GPL version 2 or later. Preserve [KeePass-NOTICE.txt](KeePass-NOTICE.txt) and [KeePass-LICENSE.txt](KeePass-LICENSE.txt); the notice links the matching upstream source. Discord, Telegram, Mailspring, and Vencord are separate installed applications and are not included in this repository.

See [README.txt](README.txt) for detailed behavior and operational notes.

## Recovery and account management

The **+ > Manage accounts** screen lists saved isolated Discord accounts. Search, rename, pin, assign an accent color, or move an account left/right. **Startup mode** chooses restore-last-session, always-open, or manual startup. **Close tab** retains the login, **Quit client** stops its desktop process, and **Remove saved** hides it from the list without deleting its account folder.

A disconnected tab now shows a loading or failure panel with **Retry** and **Restart account**. A native window that stays untitled is detached to a recovery screen after 45 seconds. Restarting requires confirmation and targets only the verified process belonging to that account. Discord still owns the sign-in flow and may require its own verification or browser handoff.

Grid tools that resize the floating tab bar to a whole cell now forward that size to the main dock; the bar remains compact. Late native maximize changes are corrected without moving editor focus, and monitor/DPI transitions recalculate layout.

**App settings** in the title-bar menu offers optional Windows startup, close-to-tray, and minimize-to-tray. These are off by default. The tray menu always offers Open and Exit; the desktop shortcut restores an already-running hidden dock.

## Vault controls

Passwords show a live local strength indicator. The history icon beside Delete opens searchable, read-only encrypted versions, with historical passwords masked until revealed. Locking closes and clears history as well as the editor.

Vault options choose an inactivity timeout of 1, 5, 10, 15, or 30 minutes (default 5) and encrypted-backup reminders every 7, 30, or 90 days, or off. The sidebar recommends a separate exported backup when due; successful exports update the reminder date. These preferences are stored in the local preferences file, never in Git.

## Native Discord rendering and restart recovery

Discord stays a top-level native desktop window owned by the dock, with a window region matching the content viewport. It is not reparented with cross-process SetParent; reparenting reused Electron windows caused blank compositor surfaces after reopening the dock. Isolated launches use Chromium's `--disable-gpu-compositing` compatibility flag, which can increase CPU work for window drawing.

Each dock run has a unique `recovery-<session-id>.xml` watchdog snapshot. A watchdog skips any client already owned by a live dock, so an old run cannot undo a newer attachment. Normal shutdown removes its own snapshot. Saved account folders and cookies are retained across close/reopen.
