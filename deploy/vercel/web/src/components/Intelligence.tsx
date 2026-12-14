import { useState, useRef, useEffect } from "react";
import { api, type Insight, type Review, type Match } from "../lib/api";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Camera, Sparkles } from "lucide-react";

const money = (v: number) =>
    (v / 100).toLocaleString("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 2,
    });
type Open = { open: (id: string) => void };

export function SmartSearch({
    query,
    open,
    visual,
}: Open & { query: string; visual: boolean }) {
    const [rows, setRows] = useState<Match[]>([]);
    const [status, setStatus] = useState("");
    const [busy, setBusy] = useState(false);
    const file = useRef<HTMLInputElement>(null);
    async function find(photo?: File) {
        setRows([]);
        setBusy(true);
        try {
            if (photo && photo.size > 2000000)
                throw new Error("Choose a photo up to 2 MB.");
            setStatus("Finding matches…");
            const result = await (photo
                ? api.visual(photo)
                : api.concepts(query.trim()));
            setRows(result.items);
            setStatus(
                result.items.length
                    ? photo
                        ? "Similar colours and shapes"
                        : "Smart matches for “" + query.trim() + "”"
                    : "No matching lots. Try a different search.",
            );
        } catch (e) {
            setStatus(e instanceof Error ? e.message : "Search unavailable");
        } finally {
            setBusy(false);
        }
    }
    return (
        <div className="smart-search">
            <div className="smart-actions">
                <Button
                    type="button"
                    variant="ghost"
                    disabled={!query.trim() || busy}
                    onClick={() => void find()}
                >
                    <Sparkles />
                    Smart search
                </Button>
                {visual && (
                    <>
                        <Button
                            disabled={busy}
                            type="button"
                            variant="ghost"
                            onClick={() => file.current?.click()}
                        >
                            <Camera />
                            Find by photo
                        </Button>
                        <Input
                            ref={file}
                            hidden
                            style={{ display: "none" }}
                            aria-label="Photo to match"
                            type="file"
                            accept="image/jpeg,image/webp,image/png"
                            onChange={(e) => {
                                const f = e.target.files?.[0];
                                e.target.value = "";
                                if (f) void find(f);
                            }}
                        />
                    </>
                )}
                <small>
                    Try “ghadi under ₹5,000”
                    {visual
                        ? " · Photos up to 2 MB, processed without saving"
                        : ""}
                </small>
            </div>
            {status && (
                <section className="account-picks">
                    <div>
                        <strong role="status">{status}</strong>
                        {!busy && (
                            <Button
                                type="button"
                                variant="ghost"
                                onClick={() => {
                                    setRows([]);
                                    setStatus("");
                                }}
                            >
                                Clear matches
                            </Button>
                        )}
                    </div>
                    <div className="pick-strip">
                        {rows.map((x) => (
                            <Button
                                type="button"
                                variant="ghost"
                                key={x.id}
                                onClick={() => open(x.id)}
                            >
                                {x.image_urls[0] && (
                                    <img src={x.image_urls[0]} alt="" />
                                )}
                                <span>
                                    {x.title}
                                    <small>
                                        {money(x.price_paise)} · {x.city}
                                    </small>
                                </span>
                            </Button>
                        ))}
                    </div>
                </section>
            )}
        </div>
    );
}

export function SellerInsights() {
    const [data, setData] = useState<Insight>();
    useEffect(()=>{void load()},[])
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    async function load() {
        setBusy(true);
        setError("");
        try {
            setData(await api.insights());
        } catch (e) {
            setError(e instanceof Error ? e.message : "Insights unavailable");
        } finally {
            setBusy(false);
        }
    }
    return (
        <section className="account-picks">
            <div>
                <strong>Seller insights · Last 30 days</strong>
                <Button
                    disabled={busy}
                    type="button"
                    variant="outline"
                    onClick={() => void load()}
                >
                    {busy
                        ? "Loading…"
                        : data
                          ? "Refresh insights"
                          : "View insights"}
                </Button>
            </div>
            {error && <p role="alert">{error}</p>}
            {data && (
                <>
                    <dl className="sales-kpis">
                        {[
                            ["Paid item value", money(data.gross_paise)],
                            ["Paid / ended", data.paid + " / " + data.ended],
                            ["Bids", data.bids],
                            ["Unique bidders", data.bidders],
                            ["Live saves now", data.live_saves],
                        ].map(([k, v]) => (
                            <div key={k}>
                                <dt>{k}</dt>
                                <dd>{v}</dd>
                            </div>
                        ))}
                    </dl>
                    <p>
                        Paid item value covers auctions that ended in this
                        period. Shipping, fees and cancelled or refunded orders
                        are excluded.
                    </p>
                    {data.categories.map((x) => (
                        <div key={x.category} className="sales-bar">
                            <span>{x.category}</span>
                            <meter
                                min={0}
                                max={data.bids}
                                value={x.bids}
                                aria-label={x.category + " bids"}
                            />
                            {x.bids} bids
                        </div>
                    ))}
                </>
            )}
        </section>
    );
}

export function ReviewDesk({ open }: Open) {
    const [data, set] = useState<Review>();
    const [error, fail] = useState("");
    useEffect(()=>{void api.reviewSignals().then(set).catch(e=>fail(e.message))},[]);
    return (
        <section className="account-picks">
            <div>
                <strong>Moderator review · Last 24 hours</strong>
                <Button
                    variant="outline"
                    onClick={() => {
                        fail("");
                        void api
                            .reviewSignals()
                            .then(set)
                            .catch((e) => {
                                set(undefined);
                                fail(e.message);
                            });
                    }}
                >
                    Refresh review
                </Button>
            </div>
            {error && <p role="alert">{error}</p>}
            {data && (
                <>
                    <p>
                        Signals require manual review. No automatic
                        restrictions.
                    </p>
                    <details><summary>Try a synthetic review case</summary><p>16 bids · 2 bidders · 45 seconds</p><p>{data.example.join(" · ")}</p></details>
                    {!data.flags.length && <p>No flagged auctions.</p>}
                    {data.flags.map((row) => (
                        <p key={row.auction_id}>
                            <Button
                                variant="ghost"
                                onClick={() => open(row.auction_id)}
                            >
                                Inspect {row.auction_id.slice(0, 8)}
                            </Button>{" "}
                            {row.bids} bids · {row.bidders} bidders ·{" "}
                            {row.reasons.join(" · ")}
                        </p>
                    ))}
                    <h3>Repeated bidder overlap · last 30 days</h3>
                      <p>Accounts appeared together on at least three lots from one seller. References are pseudonymous. Review context before taking action.</p>
                      {!data.relationships.length&&<p>No repeated bidder pairs found.</p>}
                      {data.relationships.map(row=><p key={row.seller_ref+row.bidder_refs.join('-')}>
                        Seller {row.seller_ref} · bidders {row.bidder_refs.join(' and ')} · {row.shared_lots} shared lots · {row.paired_bids} paired bids · {row.signal}
                      </p>)}
                      <h3>First recommendations opened within 24 hours</h3>
                    {data.experiment.map((x) => (
                        <p key={x.variant}>
                            {x.variant} · {x.opened} of {x.accounts} accounts
                        </p>
                    ))}
                    {!data.experiment.length && (
                        <p>Waiting for opted-in accounts.</p>
                    )}
                    <section className="model-info"><strong>MLflow · Registry snapshot</strong>
                    <p>{data.registry.name} · v{data.registry.version} · {data.registry.training} synthetic training rows · {data.registry.holdout} holdout rows</p><small>Run {data.registry.run}</small></section>
                    <h3>Price model · Synthetic mean absolute error</h3>
                    <p>
                        {Object.entries(data.synthetic_mae_paise)
                            .map(([k, v]) => k + " " + money(v))
                            .join(" · ")}
                    </p>
                </>
            )}
        </section>
    );
}
