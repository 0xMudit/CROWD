import { Suggestions } from "../Suggestions";
import { discovery } from "../../shared/discovery";
import { router, useLocalSearchParams, useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { Text, AppState } from "react-native";
import { randomUUID } from "expo-crypto";
import {
    api,
    ApiError,
    message,
    money,
    practice,
    session,
    type Lot,
} from "../client";
import {
    ConfirmDialog,
    PhotoGallery,
    Action,
    Screen,
    Notice,
    styles,
} from "../ui";

export default function Detail() {
    const { id } = useLocalSearchParams<{ id: string }>();
    if (!id || !/^[a-f0-9-]{36}$/i.test(id))
        return (
            <Screen>
                <Notice value="Invalid auction link" />
            </Screen>
        );
    return <LotDetail key={id} id={id} />;
}
type Retry = { key: string; amount: number };
function LotDetail({ id }: { id: string }) {
    const [signedIn, setSignedIn] = useState(false);
    const [lot, setLot] = useState<Lot>();
    const [history, setHistory] = useState<number[]>([]);
    const [saved, setSaved] = useState(false);
    const [status, setStatus] = useState("");
    const [offline, setOffline] = useState(false);
    const [busy, setBusy] = useState(false);
    const [pending, setPending] = useState<Retry>();
    const [retry, setRetry] = useState<Retry>();
    const [now, setNow] = useState(() => Date.now());
    const [revision, setRevision] = useState(0);
    useFocusEffect(
        useCallback(() => {
            if (!practice)
                void session()
                    .then((token) =>
                        token
                            ? api("discovery/views/" + id, "POST")
                            : undefined,
                    )
                    .catch(() => {});
        }, [id]),
    );
    const currentSession = useRef<string | null>(null);
    const lock = useRef(false);
    const path = "auctions/" + id;
    useFocusEffect(
        useCallback(() => {
            let live = true;
            let loading = false;
            async function refresh() {
                if (loading) return;
                loading = true;
                try {
                    const [detail, bids] = await Promise.all([
                        api<Lot>(path),
                        api<{ items: { amount_paise: number }[] }>(
                            path + "/bids",
                        ),
                    ]);
                    if (live) {
                        setLot(detail);
                        discovery.learn(detail, "view");
                        setHistory(bids.items.map((b) => b.amount_paise));
                        setOffline(false);
                    }
                } catch {
                    if (live) setOffline(true);
                } finally {
                    loading = false;
                }
            }
            void refresh();
            void session()
                .then(async (token) => {
                    if (!live) return;
                    if (currentSession.current !== token) {
                        setRetry(undefined);
                        setSaved(false);
                        setStatus("");
                        currentSession.current = token;
                    }
                    setSignedIn(!!token);
                    if (token) {
                        const saved = await api<{ items: Lot[] }>(
                            "me/watchlist",
                        );
                        if (live)
                            setSaved(saved.items.some((l) => l.id === id));
                    } else if (live) setSaved(false);
                })
                .catch(() => {});
            const tick = setInterval(() => setNow(Date.now()), 1000);
            const poll = setInterval(refresh, 6000);
            const foreground = AppState.addEventListener("change", (state) => {
                if (state === "active") void refresh();
            });
            return () => {
                live = false;
                setSignedIn(false);
                setPending(undefined);
                clearInterval(tick);
                clearInterval(poll);
                foreground.remove();
            };
        }, [id, path, revision]),
    );
    async function send(attempt: Retry) {
        if (lock.current) return;
        lock.current = true;
        setBusy(true);
        try {
            await api(
                path + "/bids",
                "POST",
                { amount_paise: attempt.amount },
                attempt.key,
            );
            if (lot) discovery.learn(lot, "bid");
            setStatus("Bid accepted. Check Account for updates.");
            setRetry(undefined);
        } catch (error) {
            const unknown = !(error instanceof ApiError) || error.status >= 500;
            setRetry(unknown ? attempt : undefined);
            setStatus(
                unknown
                    ? "Result unknown. Retry the same bid."
                    : message(error),
            );
        } finally {
            setRevision((n) => n + 1);
            lock.current = false;
            setBusy(false);
        }
    }
    async function toggle() {
        if (lock.current) return;
        lock.current = true;
        setBusy(true);
        try {
            await api(path + "/watchlist", saved ? "DELETE" : "PUT");
            if (lot) discovery.learn(lot, saved ? "remove" : "save");
            setSaved(!saved);
        } catch (error) {
            setStatus(message(error));
        } finally {
            lock.current = false;
            setBusy(false);
        }
    }
    const remaining = lot
        ? Math.ceil((Date.parse(lot.end_at) - now) / 1000)
        : 0;
    const minimum = lot?.next_minimum_paise;
    return (
        <Screen>
            <Action
                variant="outline"
                title="Back to auctions"
                onPress={() => router.navigate("/")}
            />
            {offline && <Notice value="Unable to refresh. Reconnecting…" />}
            {lot && (
                <>
                    <PhotoGallery title={lot.title} urls={lot.image_urls} />
                    <Text style={styles.title}>{lot.title}</Text>
                    <Text style={styles.text}>{lot.description}</Text>
                    <Text style={styles.text}>
                        {lot.current_bid_paise ? "Current" : "Starting"}{" "}
                        {money(
                            lot.current_bid_paise ?? lot.starting_price_paise,
                        )}
                    </Text>
                    <Text style={styles.text}>
                        {remaining > 0 && lot.status === "active"
                            ? Math.floor(remaining / 60) +
                              "m " +
                              (remaining % 60) +
                              "s left"
                            : "Closed"}
                    </Text>
                    {pending && (
                        <ConfirmDialog
                            title={lot.title}
                            detail={
                                remaining <= 0
                                    ? "Auction closed"
                                    : minimum !== pending.amount
                                      ? "The minimum changed. Cancel to review it."
                                      : "Place a bid of " +
                                        money(pending.amount) +
                                        "?"
                            }
                            disabled={
                                offline ||
                                busy ||
                                remaining <= 0 ||
                                lot.status !== "active" ||
                                minimum !== pending.amount
                            }
                            onDismiss={() => setPending(undefined)}
                            onConfirm={() => {
                                setPending(undefined);
                                void send(pending);
                            }}
                        />
                    )}
                    <Notice value={status} />
                    {!signedIn ? (
                        <Action
                            title={
                                practice
                                    ? "Join practice to bid"
                                    : "Sign in to bid"
                            }
                            onPress={() => router.navigate("/account")}
                        />
                    ) : (
                        <>
                            {retry ? (
                                <Action
                                    title={"Retry " + money(retry.amount)}
                                    disabled={busy}
                                    onPress={() => void send(retry)}
                                />
                            ) : (
                                minimum != null && (
                                    <Action
                                        disabled={
                                            offline ||
                                            busy ||
                                            remaining <= 0 ||
                                            lot.status !== "active" ||
                                            Date.parse(lot.start_at) > now
                                        }
                                        title={"Bid " + money(minimum)}
                                        onPress={() =>
                                            setPending({
                                                amount: minimum,
                                                key: randomUUID(),
                                            })
                                        }
                                    />
                                )
                            )}
                            <Action
                                title={
                                    saved ? "Remove from saved" : "Save auction"
                                }
                                disabled={busy}
                                onPress={() => void toggle()}
                            />
                        </>
                    )}
                    <Text style={styles.title}>Recent bids</Text>
                    <Suggestions source={id} />
                    {history.map((value, i) => (
                        <Text key={i} style={styles.text}>
                            Member · {money(value)}
                        </Text>
                    ))}
                </>
            )}
        </Screen>
    );
}
