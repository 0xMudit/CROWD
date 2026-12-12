import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Image, Text, View } from "react-native";
import { api, image, message, money, type Lot } from "./client";
import { Action, Field, Notice, Screen, styles } from "./ui";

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
    return (
        <Screen>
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
            {items.map((lot) => (
                <View key={lot.id} style={styles.card}>
                    <Image
                        source={{ uri: image(lot.image_urls[0]) }}
                        accessibilityLabel={lot.title}
                        style={styles.photo}
                    />
                    <Text style={styles.title}>{lot.title}</Text>
                    <Text style={styles.text}>
                        {lot.city} ·{" "}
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
                </View>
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
