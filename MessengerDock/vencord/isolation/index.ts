import definePlugin from "@utils/types";
import { FluxDispatcher } from "@webpack/common";

// Messenger Dock runs several Discord accounts side by side. Each one would
// otherwise reach outside its own window: global hotkeys fire in every app
// (and in every account at once), the process scanner watches running games,
// and the in-game overlay injects into them. This keeps each client inside
// its tab. Shortcuts that only work while Discord is focused are unaffected.
function disableOverlay() {
    // Persisted in this client's own local settings, like the toggle in
    // User Settings > Game Overlay. Deferred so it never runs mid-dispatch.
    setTimeout(() => FluxDispatcher.dispatch({ type: "OVERLAY_SET_ENABLED", legacyEnabled: false, oopEnabled: false }), 0);
}

export default definePlugin({
    name: "MessengerIsolation",
    description: "Keeps docked Discord clients inside their window: no global hotkeys, game detection or in-game overlay.",
    authors: [{ name: "Messenger Dock", id: 0n }],
    enabledByDefault: true,
    patches: [
        {
            // Discord's wrapper around its native utilities module.
            find: "inputEventRegister(parseInt",
            replacement: [
                {
                    // System-wide keybinds (mute, deafen, push to talk, overlay toggle).
                    match: /inputEventRegister\(\i,\i,\i,\i\)\{(?=this\.getDiscordUtils\(\))/,
                    replace: "$&return;"
                },
                {
                    // Scanning running processes for games and launchers.
                    match: /setObservedGamesCallback\(\i,\i,\i,\i\)\{(?=try)/,
                    replace: "$&return;"
                }
            ]
        }
    ],
    flux: {
        CONNECTION_OPEN: disableOverlay
    },
    start() {
        disableOverlay();
    }
});
