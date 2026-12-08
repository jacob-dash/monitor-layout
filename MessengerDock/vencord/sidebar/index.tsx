import definePlugin from "@utils/types";
import "./style.css";

const hiddenRows = new Set<HTMLElement>();
let observer: MutationObserver | undefined;

function hideShortcuts() {
    for (const link of document.querySelectorAll<HTMLElement>(
        'nav a[href="/store"], nav a[href="/shop"], nav a[href="/quest-home"], nav a[href="/quests"]'
    )) {
        const row = link.closest<HTMLElement>('li, [role="listitem"]') || link;
        row.classList.add("md-sidebar-hidden-row");
        hiddenRows.add(row);
    }
    for (const row of hiddenRows) if (!row.isConnected) hiddenRows.delete(row);
}

export default definePlugin({
    name: "MessengerSidebar",
    description: "Keeps Friends visible and hides Nitro, Shop, and Quests in the DM sidebar.",
    authors: [{ name: "Messenger Dock", id: 0n }],
    enabledByDefault: true,
    start() {
        hideShortcuts();
        observer = new MutationObserver(hideShortcuts);
        observer.observe(document.body, { childList: true, subtree: true });
    },
    stop() {
        observer?.disconnect();
        observer = undefined;
        for (const row of hiddenRows) row.classList.remove("md-sidebar-hidden-row");
        hiddenRows.clear();
    }
});
