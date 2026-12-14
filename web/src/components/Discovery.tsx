import { useEffect, useState } from "react";
import { api, type Suggestion } from "../lib/api";
import { Button } from "./ui/button";

const money = (p: number) =>
    (p / 100).toLocaleString("en-IN", { style: "currency", currency: "INR" });

export function Discovery({
    source,
    open,
    refresh = "",
}: {
    source?: string;
    open: (id: string) => void;
    refresh?: string;
}) {
    const [enabled, setEnabled] = useState<boolean>();
    const [items, setItems] = useState<Suggestion[]>([]);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [revision, reload] = useState(0);
    useEffect(() => {
        let live = true;
        if (busy) return;
        const load = async () => {
            if (source) {
                const result = await api.similar(source);
                if (live) setItems(result.items);
            } else {
                const result = await api.accountPicks();
                if (live) {
                    setEnabled(result.enabled);
                    setItems(result.items);
                }
            }
        };
        void load().catch(() => {
            if (live && !source)
                setError("Account picks unavailable. Try again.");
        });
        return () => {
            live = false;
        };
    }, [source, refresh, revision, busy]);
    async function toggle() {
        setBusy(true);
        setError("");
        try {
            const result = await api.setDiscovery(!enabled);
            setEnabled(result.enabled);
            setItems([]);
        } catch {
            setError("Could not change account settings. Try again.");
        } finally {
            setBusy(false);
        }
    }
    if (source && !items.length) return null;
    if (!source && enabled === undefined && !error) return null;
    return (
        <section
            className="account-picks"
            aria-label={source ? "Similar auctions" : "Account picks"}
        >
            <div>
                <strong>
                    {source ? "Similar auctions" : "Across your devices"}
                </strong>
                {!source && enabled !== undefined && (
                    <Button
                        variant="outline"
                        type="button"
                        disabled={busy}
                        onClick={() => void toggle()}
                    >
                        {enabled
                            ? "Turn off & delete history"
                            : "Enable account picks"}
                    </Button>
                )}
            </div>
            {!source && (
                <p>
                    Use the last 30 days of views, saves and bids for account
                    picks. Separate from this tab’s spotlight. Up to 200
                    signals, cleared here when disabled. We compare two rankings
                    and record whether you open a first pick within 24 hours.
                </p>
            )}
            {error && (
                <Button
                    variant="ghost"
                    onClick={() => {
                        setError("");
                        reload((n) => n + 1);
                    }}
                >
                    {error}
                </Button>
            )}
            {!!items.length && (
                <div className="pick-strip">
                    {items.map((item) => (
                        <Button
                            type="button"
                            key={item.id}
                            variant="ghost"
                            onClick={() => {
                                if (!source)
                                    void api
                                        .pickOpened(item.id)
                                        .catch(() => {});
                                open(item.id);
                            }}
                        >
                            {item.image_urls[0] && (
                                <img alt="" src={item.image_urls[0]} />
                            )}
                            <span>
                                {item.title}
                                <small>
                                    {money(item.price_paise)} · {item.reason}
                                </small>
                            </span>
                        </Button>
                    ))}
                </div>
            )}
        </section>
    );
}

export function PricePreview({
    category,
    condition,
    start,
}: {
    category: string;
    condition: string;
    start: number;
}) {
    const [message, setMessage] = useState("");
    const [busy, setBusy] = useState(false);
    async function estimate() {
        setBusy(true);
        try {
            const result = await api.forecast(category, condition, start);
            setMessage(
                money(result.final_paise) +
                    " estimate · likely range " +
                    money(result.lower_paise) +
                    "–" +
                    money(result.upper_paise) +
                    " · P90 holdout error " +
                    money(result.absolute_error_p90_paise) +
                    " · " +
                    result.source +
                    " (" +
                    result.sample_count +
                    " training rows) · Advisory only",
            );
        } catch (e) {
            setMessage(e instanceof Error ? e.message : "Estimate unavailable");
        } finally {
            setBusy(false);
        }
    }
    return (
        <div className="seller-wide account-picks">
            <Button
                type="button"
                variant="outline"
                disabled={busy || !start}
                onClick={() => void estimate()}
            >
                {busy ? "Estimating…" : "Estimate closing price"}
            </Button>
            <p role="status">{message}</p>
        </div>
    );
}
