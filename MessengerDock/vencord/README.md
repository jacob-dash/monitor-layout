# Messenger Sidebar

A minimal Vencord plugin that hides Nitro Home, Shop, and Quests in the DM sidebar, leaving Friends visible. Disabling it restores those shortcuts. It has no message collection, summary page, API calls, or API-key configuration.

Run `..\install-sidebar.ps1` in PowerShell to typecheck, build, and install, or use `-BuildOnly` to build without installing. Requires Git, Node 22+, and Corepack/pnpm. The source revision is pinned. The installed distribution is backed up to `%LOCALAPPDATA%\MessengerDock\VencordBackup-*`. Restart Discord after installing.

Automatic Vencord updates are disabled for the custom build; Discord updates normally. Review compatibility before upgrading the pinned revision. Older distribution backups may contain the retired Catch up plugin.
