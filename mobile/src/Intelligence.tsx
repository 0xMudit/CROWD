import { useCallback, useState, useRef } from "react";
import { useFocusEffect, router } from "expo-router";
import { Image, Text, Pressable, ScrollView, View } from "react-native";
import * as Picker from "expo-image-picker";
import { api, money, image, message } from "./client";
import { Card, Action, Notice, styles } from "./ui";

type Summary = {
    gross_paise: number;
    paid: number;
    ended: number;
    bids: number;
    bidders: number;
    live_saves: number;
    categories: { category: string; bids: number }[];
};
type Match = {
    id: string;
    city: string;
    price_paise: number;
    title: string;
    image_urls: string[];
};
export function Insights() {
    const [data, set] = useState<Summary>();
    const [busy, loading] = useState(false);
    const [error, fail] = useState("");
    const generation = useRef(0);
    useFocusEffect(
        useCallback(() => {
            loading(false);
            return () => {
                generation.current++;
                set(undefined);
                fail("");
            };
        }, []),
    );
    async function load() {
        const current = generation.current;
        loading(true);
        fail("");
        try {
            const result = await api<Summary>("discovery/seller");
            if (current === generation.current) set(result);
        } catch (e) {
            if (current === generation.current) {
                set(undefined);
                fail(message(e));
            }
        } finally {
            if (current === generation.current) loading(false);
        }
    }
    return (
        <View style={{ gap: 10 }}>
            <Action
                variant="outline"
                title={
                    data
                        ? "Refresh seller insights"
                        : "Seller insights · 30 days"
                }
                disabled={busy}
                onPress={() => void load()}
            />
            <Notice value={error} />
            {data && (
                <Card>
                    <Text style={styles.kicker}>
                        Paid item value · last 30 days
                    </Text>
                    <Text style={styles.heading}>
                        {money(data.gross_paise)}
                    </Text>
                    <Text style={styles.text}>
                        {data.paid} paid of {data.ended} ended · {data.bids}{" "}
                        bids · {data.bidders} bidders
                    </Text>
                    <Text style={styles.footnote}>
                        {data.live_saves} saves on live auctions now
                    </Text>
                    {data.categories.map((c) => (
                        <Text style={styles.text} key={c.category}>
                            {c.category} · {c.bids} bids
                        </Text>
                    ))}
                </Card>
            )}
        </View>
    );
}
export function MatchSearch({
    query,
    visual,
}: {
    query: string;
    visual: boolean;
}) {
    const [rows, set] = useState<Match[]>([]);
    const [busy, loading] = useState(false);
    const [notice, show] = useState("");
    async function find(photo: boolean) {
        loading(true);
        show("");
        set([]);
        try {
            let data;
            if (photo) {
                const selection = await Picker.launchImageLibraryAsync({
                    mediaTypes: ["images"],
                });
                if (selection.canceled) return;
                const asset = selection.assets[0];
                if (!asset.fileSize || asset.fileSize > 2000000)
                    throw new Error("Choose an image up to 2 MB.");
                const type = asset.mimeType ?? "image/jpeg";
                data = new FormData();
                data.append("file", {
                    uri: asset.uri,
                    type,
                    name: "match." + type.split("/")[1],
                } as unknown as Blob);
            }
            const response = await api<{ items: Match[] }>(
                photo
                    ? "discovery/visual"
                    : "discovery/search?q=" + encodeURIComponent(query.trim()),
                photo ? "POST" : "GET",
                data,
            );
            set(response.items);
            show(
                !response.items.length
                    ? "No matches found."
                    : photo
                      ? "Similar colours and shapes"
                      : "Smart matches for " + query.trim(),
            );
        } catch (e) {
            show(message(e));
        } finally {
            loading(false);
        }
    }
    return (
        <View style={{ gap: 10 }}>
            <Text style={styles.footnote}>
                Try “ghadi under ₹5,000”
                {visual
                    ? " · Photos up to 2 MB are processed without saving"
                    : ""}
            </Text>
            {!!query.trim() && (
                <Action
                    variant="outline"
                    title="Smart search"
                    disabled={busy}
                    onPress={() => void find(false)}
                />
            )}
            {visual && (
                <Action
                    variant="outline"
                    title="Find by photo"
                    disabled={busy}
                    onPress={() => void find(true)}
                />
            )}
            <Notice value={busy ? "Matching…" : notice} />
            {!!rows.length && (
                <ScrollView horizontal contentContainerStyle={{ gap: 12 }}>
                    {rows.map((x) => (
                        <Pressable
                            key={x.id}
                            accessibilityRole="button"
                            style={{ width: 165, gap: 6 }}
                            onPress={() =>
                                router.navigate({
                                    pathname: "/auction",
                                    params: { id: x.id },
                                })
                            }
                        >
                            {x.image_urls[0] && (
                                <Image
                                    source={{ uri: image(x.image_urls[0]) }}
                                    style={styles.photo}
                                />
                            )}
                            <Text numberOfLines={2} style={styles.text}>
                                {x.title}
                            </Text>
                            <Text style={styles.footnote}>
                                {x.city} · {money(x.price_paise)}
                            </Text>
                        </Pressable>
                    ))}
                </ScrollView>
            )}
            {notice && (
                <Action
                    title="Clear matches"
                    variant="outline"
                    onPress={() => {
                        show("");
                        set([]);
                    }}
                />
            )}
        </View>
    );
}
