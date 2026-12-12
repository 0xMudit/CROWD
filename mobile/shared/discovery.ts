// Shared by Expo and Vite. Model weights and feedback never leave this process.
type Item = {
    id: string;
    category: string;
    starting_price_paise: number;
    end_at: string;
    status: string;
};
type Signal = "view" | "save" | "bid" | "less" | "remove";
const strength = { view: 0.32, save: 1, bid: 1.5, less: 1.4, remove: 0.45 };

function features(item: Item): [string, number][] {
    const band = Math.floor(Math.log2(Math.max(1, item.starting_price_paise)));
    return [
        ["category:" + item.category, 1],
        ["price:" + band, 0.55],
    ];
}

export function createDiscovery() {
    let enabled = false;
    let revision = 0;
    const weights = new Map<string, number>();
    const visited = new Set<string>();
    const dismissed = new Set<string>();
    const listeners = new Set<() => void>();
    function publish() {
        revision++;
        listeners.forEach((listener) => listener());
    }
    function score(item: Item) {
        return features(item).reduce(
            (sum, [key, value]) => sum + (weights.get(key) ?? 0) * value,
            0,
        );
    }
    return {
        subscribe(callback: () => void) {
            listeners.add(callback);
            return () => {
                listeners.delete(callback);
            };
        },
        snapshot: () => revision,
        enabled: () => enabled,
        reset(optIn = false) {
            enabled = optIn;
            weights.clear();
            visited.clear();
            dismissed.clear();
            publish();
        },
        learn(item: Item, signal: Signal) {
            if (!enabled || item.status !== "active" || !item.category) return;
            if (signal === "view" && visited.has(item.id)) return;
            visited.add(item.id);
            if (signal === "less") dismissed.add(item.id);
            if (signal === "save" || signal === "bid")
                dismissed.delete(item.id);
            // Online logistic regression with L2 shrinkage and weighted implicit feedback.
            const target = signal === "less" || signal === "remove" ? 0 : 1;
            const prediction = 1 / (1 + Math.exp(-score(item)));
            const step = strength[signal] * (target - prediction);
            weights.forEach((v, key) => weights.set(key, v * 0.98));
            for (const [key, x] of features(item)) {
                weights.set(key, (weights.get(key) ?? 0) + step * x);
            }
            publish();
        },
        pick<T extends Item>(items: T[], now = Date.now()) {
            const candidates = items.filter(
                (item) =>
                    item.status === "active" &&
                    Date.parse(item.end_at) > now &&
                    !dismissed.has(item.id),
            );
            const fresh = candidates.filter((item) => !visited.has(item.id));
            const pool = fresh.length ? fresh : candidates;
            const item = pool.sort((a, b) => score(b) - score(a))[0];
            if (!item) return;
            const [category, price] = features(item);
            const reason = !enabled
                ? "Closing soon"
                : (weights.get(category[0]) ?? 0) > 0
                  ? "More in " + item.category.replace(/_/g, " ")
                  : score(item) > 0 && (weights.get(price[0]) ?? 0) > 0
                    ? "Similar starting price"
                    : "Explore something new";
            return { item, reason };
        },
    };
}
export const discovery = createDiscovery();
