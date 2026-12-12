import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Image, Text, ScrollView, Pressable } from "react-native";
import { api, image, message, money, practice, session } from "./client";
import { Card, Action, Notice, styles } from "./ui";

type Pick = {
    id: string;
    title: string;
    price_paise: number;
    reason: string;
    image_urls: string[];
};
export function Suggestions({ source }: { source?: string }) {
    const [items, setItems] = useState<Pick[]>([]);
    const [enabled, setEnabled] = useState<boolean>();
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [changeError, setChangeError] = useState("");

    useFocusEffect(
        useCallback(() => {
            let live = true;
            const load = async () => {
                if (!source && (practice || !(await session()))) return;
                const data = await api<{ enabled?: boolean; items: Pick[] }>(
                    source ? "discovery/similar/" + source : "discovery/picks",
                );
                if (live) {
                    setEnabled(data.enabled);
                    setItems(data.items);
                    setError("");
                }
            };
            if (!busy) {
                void load().catch((e) => {
                    if (live && !source) setError(message(e));
                });
            }
            return () => {
                live = false;
                setItems([]);
                setEnabled(undefined);
                setError("");
            };
        }, [source, busy]),
    );
    async function retryLoad() {
        try {
            const data = await api<{ enabled: boolean; items: Pick[] }>(
                "discovery/picks",
            );
            setEnabled(data.enabled);
            setItems(data.items);
            setError("");
        } catch (e) {
            setError(message(e));
        }
    }
    async function toggle() {
        setChangeError("");
        setBusy(true);
        try {
            await api("discovery/preferences", "PUT", { enabled: !enabled });
        } catch (e) {
            setChangeError(message(e));
        } finally {
            setBusy(false);
        }
    }
    if (source && !items.length) return null;
    if (!source && enabled === undefined && !error && !busy) return null;
    return (
        <Card>
            <Text style={styles.kicker}>
                {source ? "Similar auctions" : "Across your devices"}
            </Text>
            {!source && (
                <Text style={styles.footnote}>
                    Use 30 days of views, saves and bids for account picks. Up
                    to 200 signals. We compare two rankings and record whether
                    you open a first pick within 24 hours.
                </Text>
            )}
            <Notice value={changeError || error} />
            {error && <Action title="Retry" onPress={() => void retryLoad()} />}
            {!source && enabled !== undefined && (
                <Action
                    disabled={busy}
                    variant="outline"
                    title={
                        enabled
                            ? "Turn off & delete history"
                            : "Enable account picks"
                    }
                    onPress={() => void toggle()}
                />
            )}
            {!!items.length && (
                <ScrollView horizontal contentContainerStyle={{ gap: 12 }}>
                    {items.map((item) => (
                        <Pressable
                            accessibilityRole="button"
                            key={item.id}
                            style={{ width: 184, gap: 6 }}
                            onPress={() => {
                                if (!source)
                                    void api(
                                        "discovery/opened/" + item.id,
                                        "POST",
                                    ).catch(() => {});
                                router.navigate({
                                    pathname: "/auction",
                                    params: { id: item.id },
                                });
                            }}
                        >
                            {item.image_urls[0] && (
                                <Image
                                    source={{ uri: image(item.image_urls[0]) }}
                                    style={styles.photo}
                                />
                            )}
                            <Text style={styles.text} numberOfLines={2}>
                                {item.title}
                            </Text>
                            <Text style={styles.footnote}>
                                {money(item.price_paise)} · {item.reason}
                            </Text>
                        </Pressable>
                    ))}
                </ScrollView>
            )}
        </Card>
    );
}

export function Forecast({
    category,
    rupees,
}: {
    category: string;
    rupees: string;
}) {
    const [value, setValue] = useState("");
    const [busy, setBusy] = useState(false);
    async function estimate() {
        setBusy(true);
        try {
            const result = await api<{
                source: string;
                sample_count: number;
                final_paise: number;
            }>("discovery/forecast", "POST", {
                category: category.trim().toLowerCase(),
                condition: "good",
                starting_price_paise: Math.round(Number(rupees) * 100),
            });
            setValue(
                money(result.final_paise) +
                    " estimated closing price if sold · " +
                    result.source +
                    " (" +
                    result.sample_count +
                    ") · Advisory only",
            );
        } catch (e) {
            setValue(message(e));
        } finally {
            setBusy(false);
        }
    }
    return (
        <>
            <Action
                variant="outline"
                disabled={busy || !Number(rupees)}
                title="Estimate closing price"
                onPress={() => void estimate()}
            />
            <Notice value={value} />
        </>
    );
}
