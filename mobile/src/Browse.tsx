import { discovery } from "../shared/discovery";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState, useSyncExternalStore } from "react";
import { Image, Text, View, Pressable } from "react-native";
import { api, image, message, money, type Lot } from "./client";
import { Card, Badge, Action, Field, Notice, Screen, styles } from "./ui";

export default function Browse({ saved = false }: { saved?: boolean }) {
    const [query, setQuery] = useState("");
    const [page, setPage] = useState(1);
    const [total, setTotal] = useState(0);
    const [items, setItems] = useState<Lot[]>([]);
    const [notice, setNotice] = useState("");
    const [refresh, setRefresh] = useState(0);
    useFocusEffect(
        useCallback(() => {
            let live = true;
            const timer = setTimeout(() => {
                setNotice("Loading…");
                api<{ items: Lot[]; total: number }>(
                    saved
                        ? "me/watchlist"
                        : "auctions?page_size=12&page=" +
                              page +
                              "&q=" +
                              encodeURIComponent(query.trim()),
                )
                    .then((data) => {
                        if (live) {
                            setItems(data.items);
                            setTotal(data.total);
                            setNotice(
                                data.items.length
                                    ? ""
                                    : "No auctions here yet.",
                            );
                        }
                    })
                    .catch((error) => {
                        if (live) {
                            setItems([]);
                            setNotice(message(error));
                        }
                    });
            }, 300);
            return () => {
                live = false;
                clearTimeout(timer);
                if (saved) setItems([]);
            };
        }, [query, page, refresh, saved]),
    );
    useSyncExternalStore(discovery.subscribe, discovery.snapshot);
    const personal = discovery.enabled();
    const spotlight = discovery.pick(items);
    const pick = spotlight?.item;
    return (
        <Screen>
            <Text style={styles.heading}>
                {saved ? "Saved lots" : "Discover"}
            </Text>
            {!saved && (
                <Field
                    placeholder="Search auctions"
                    maxLength={120}
                    value={query}
                    onChangeText={(v) => {
                        setQuery(v);
                        setPage(1);
                    }}
                />
            )}
            <Notice value={notice} />
            <Action title="Refresh" onPress={() => setRefresh((x) => x + 1)} />
            {!saved && (pick || personal) && (
                <View style={styles.spotlight}>
                    {pick && (
                        <>
                            <Text style={styles.kicker}>
                                {personal ? "For you" : "Spotlight"} /{" "}
                                {spotlight.reason}
                            </Text>
                            <Image
                                source={{ uri: image(pick.image_urls[0]) }}
                                resizeMode="contain"
                                style={styles.cover}
                                accessibilityLabel={pick.title}
                            />
                            <Text style={styles.heading} numberOfLines={2}>
                                {pick.title}
                            </Text>
                            <Text style={styles.text}>
                                {pick.city} ·{" "}
                                {money(
                                    pick.current_bid_paise ??
                                        pick.starting_price_paise,
                                )}
                            </Text>
                            <Action
                                title="Explore lot ↗"
                                onPress={() =>
                                    router.push({
                                        pathname: "/auction",
                                        params: { id: pick.id },
                                    })
                                }
                            />
                            {personal && (
                                <Action
                                    variant="outline"
                                    title="Show less"
                                    onPress={() =>
                                        discovery.learn(pick, "less")
                                    }
                                />
                            )}
                        </>
                    )}
                    <Text style={styles.footnote}>
                        {personal
                            ? "Learning from views, saves and bids this session."
                            : "Use views, saves and bids for picks this session only."}
                    </Text>
                    <Pressable
                        accessibilityRole="button"
                        accessibilityState={{ selected: personal }}
                        onPress={() => discovery.reset(!personal)}
                        style={{ minHeight: 44, justifyContent: "center" }}
                    >
                        <Text style={styles.kicker}>
                            {personal
                                ? "Turn off & clear"
                                : "Personalize picks"}
                        </Text>
                    </Pressable>
                </View>
            )}
            {!saved && items.length > 0 && (
                <Text style={styles.title}>Live auctions</Text>
            )}
            {items.map((lot) => (
                <Card key={lot.id}>
                    <Badge value={lot.city} />
                    <Image
                        source={{ uri: image(lot.image_urls[0]) }}
                        accessibilityLabel={lot.title}
                        style={styles.photo}
                    />
                    <Text style={styles.title}>{lot.title}</Text>
                    <Text style={styles.text}>
                        {money(
                            lot.current_bid_paise ?? lot.starting_price_paise,
                        )}
                    </Text>
                    <Action
                        title="View auction"
                        onPress={() =>
                            router.push({
                                pathname: "/auction",
                                params: { id: lot.id },
                            })
                        }
                    />
                </Card>
            ))}
            {page > 1 && (
                <Action title="Previous" onPress={() => setPage(page - 1)} />
            )}
            {!saved && page * 12 < total && (
                <Action title="Next" onPress={() => setPage(page + 1)} />
            )}
        </Screen>
    );
}
