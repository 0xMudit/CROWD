import { AndroidImportance } from "expo-notifications";
import { register } from "../device";
import { useCallback, useState } from "react";
import { Platform, Text } from "react-native";
import { useFocusEffect, router } from "expo-router";
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import {
    api,
    deviceKey,
    message,
    money,
    practice,
    saveSession,
    session,
    type Order,
} from "../client";
import { Card, Badge, Action, Field, Notice, Screen, styles } from "../ui";

type MyBid = {
    auction_id: string;
    title: string;
    amount_paise: number;
    current_bid_paise: number;
    auction_status: string;
};
type Pref = {
    category: string;
    push_enabled: boolean;
    email_enabled: boolean;
    in_app_enabled: boolean;
};

export default function Account() {
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [name, setName] = useState("");
    const [notice, setNotice] = useState("");
    const [busy, setBusy] = useState(false);
    const [orders, setOrders] = useState<Order[]>([]);
    const [bids, setBids] = useState<MyBid[]>([]);
    const [prefs, setPrefs] = useState<Pref[]>([]);
    const [revision, refresh] = useState(0);
    useFocusEffect(
        useCallback(() => {
            let live = true;
            async function load() {
                if (!(await session())) {
                    if (live) setName("");
                    return;
                }
                const profile = await api<{ display_name: string }>("me");
                const [sales, activity, preferences] = await Promise.all([
                    api<{ items: Order[] }>("me/orders"),
                    api<{ items: MyBid[] }>("me/bids"),
                    practice
                        ? { items: [] }
                        : api<{ items: Pref[] }>("me/notification-preferences"),
                ]);
                if (live) {
                    setName(profile.display_name);
                    setOrders(sales.items);
                    setBids(activity.items);
                    setPrefs(preferences.items);
                }
            }
            void load().catch((error) => {
                if (live) {
                    setName("");
                    setNotice(message(error));
                }
            });
            return () => {
                live = false;
            };
        }, [revision]),
    );
    async function perform(action: () => Promise<void>) {
        setBusy(true);
        setNotice("");
        try {
            await action();
            refresh((n) => n + 1);
        } catch (error) {
            setNotice(message(error));
        } finally {
            setBusy(false);
        }
    }
    async function login() {
        const result = await api<{ access_token: string }>(
            practice ? "practice/guest" : "auth/token",
            "POST",
            practice ? undefined : { email: email.trim(), password },
        );
        setPassword("");
        await saveSession(result.access_token);
    }
    async function logout() {
        const id = await SecureStore.getItemAsync(deviceKey);
        try {
            if (id) await api("me/push-devices/" + id, "DELETE");
        } finally {
            await SecureStore.deleteItemAsync(deviceKey);
            await saveSession("");
            setName("");
            setBids([]);
            setOrders([]);
        }
    }
    async function enable() {
        if (Platform.OS === "android")
            await Notifications.setNotificationChannelAsync("default", {
                name: "Auction alerts",
                importance: AndroidImportance.DEFAULT,
            });
        if (!(await Notifications.requestPermissionsAsync()).granted)
            throw new Error("Allow notifications in device settings.");
        await register(
            String((await Notifications.getDevicePushTokenAsync()).data),
        );
        setNotice("Device connected. Choose alerts below.");
    }
    return (
        <Screen>
            <Notice value={notice} />
            {!name ? (
                <>
                    {!practice && (
                        <>
                            <Field
                                placeholder="Email"
                                autoCapitalize="none"
                                value={email}
                                onChangeText={setEmail}
                            />
                            <Field
                                placeholder="Password"
                                secureTextEntry
                                value={password}
                                onChangeText={setPassword}
                            />
                        </>
                    )}
                    <Action
                        disabled={busy}
                        title={practice ? "Join practice auction" : "Sign in"}
                        onPress={() => void perform(login)}
                    />
                </>
            ) : (
                <>
                    <Text style={styles.title}>{name}</Text>
                    <Action
                        title="Refresh activity"
                        onPress={() => refresh((n) => n + 1)}
                    />
                    <Action
                        title="Sign out"
                        disabled={busy}
                        onPress={() => void perform(logout)}
                    />
                    <Text style={styles.title}>Orders</Text>
                    {orders.map((order) => (
                        <Card key={order.id}>
                            <Badge value={order.status.replaceAll("_", " ")} />
                            <Text style={styles.text}>
                                {order.is_buyer ? "Bought" : "Sold"} ·{" "}
                                {money(order.total_paise)}
                            </Text>
                            {practice &&
                                order.is_buyer &&
                                order.status === "awaiting_payment" && (
                                    <Action
                                        disabled={busy}
                                        title="Simulate payment"
                                        onPress={() =>
                                            void perform(async () => {
                                                await api(
                                                    "practice/pay/" + order.id,
                                                    "POST",
                                                );
                                            })
                                        }
                                    />
                                )}
                            {!order.is_buyer && order.status === "paid" && (
                                <Dispatch
                                    id={order.id}
                                    refresh={() => refresh((n) => n + 1)}
                                />
                            )}
                        </Card>
                    ))}
                    <Text style={styles.title}>My bids</Text>
                    {bids.map((bid, i) => (
                        <Action
                            key={i}
                            title={
                                bid.title +
                                " · " +
                                money(bid.amount_paise) +
                                " · " +
                                (bid.amount_paise < bid.current_bid_paise
                                    ? "Outbid"
                                    : bid.auction_status === "active"
                                      ? "Leading"
                                      : "Ended")
                            }
                            onPress={() =>
                                router.push({
                                    pathname: "/auction",
                                    params: { id: bid.auction_id },
                                })
                            }
                        />
                    ))}
                    {!practice && (
                        <>
                            <Action
                                title="Connect device for alerts"
                                disabled={busy}
                                onPress={() => void perform(enable)}
                            />
                            {prefs.map((pref) => (
                                <Action
                                    key={pref.category}
                                    title={
                                        pref.category +
                                        " push · " +
                                        (pref.push_enabled ? "on" : "off")
                                    }
                                    disabled={busy}
                                    onPress={() =>
                                        void perform(async () => {
                                            await api(
                                                "me/notification-preferences",
                                                "PUT",
                                                {
                                                    ...pref,
                                                    push_enabled:
                                                        !pref.push_enabled,
                                                },
                                            );
                                        })
                                    }
                                />
                            ))}
                        </>
                    )}
                </>
            )}
        </Screen>
    );
}

function Dispatch({ id, refresh }: { id: string; refresh: () => void }) {
    const [carrier, setCarrier] = useState("");
    const [tracking, setTracking] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    async function ship() {
        setBusy(true);
        try {
            await api("orders/" + id + "/shipment", "PUT", {
                carrier_name: carrier.trim(),
                tracking_reference: tracking.trim(),
            });
            refresh();
        } catch (e) {
            setError(message(e));
        } finally {
            setBusy(false);
        }
    }
    return (
        <>
            <Field
                placeholder="Carrier"
                value={carrier}
                onChangeText={setCarrier}
            />
            <Field
                placeholder="Tracking reference"
                value={tracking}
                onChangeText={setTracking}
            />
            <Notice value={error} />
            <Action
                title="Mark shipped"
                disabled={busy}
                onPress={() => void ship()}
            />
        </>
    );
}
