import { Text } from "react-native";
import { Tabs, router } from "expo-router";
import { useEffect } from "react";
import * as Notifications from "expo-notifications";
import { colors } from "../ui";
import * as SecureStore from "expo-secure-store";
import { register } from "../device";
import { practice, deviceKey, session } from "../client";

const handled = new Set<string>();
export default function Root() {
    useEffect(() => {
        function visit(response: Notifications.NotificationResponse | null) {
            if (!response) return;
            const { identifier, content } = response.notification.request;
            if (handled.has(identifier)) return;
            handled.add(identifier);
            if (handled.size > 100)
                handled.delete(handled.values().next().value!);
            const target = content.data?.auction_id;
            if (typeof target === "string" && /^[a-f0-9-]{36}$/i.test(target))
                router.push({ pathname: "/auction", params: { id: target } });
            else router.push("/account");
        }
        const sub =
            Notifications.addNotificationResponseReceivedListener(visit);
        void Notifications.getLastNotificationResponseAsync()
            .then(visit)
            .catch(() => {});
        const rotation = Notifications.addPushTokenListener((token) => {
            void Promise.all([SecureStore.getItemAsync(deviceKey), session()])
                .then(([id, auth]) => {
                    if (id && auth && !practice)
                        return register(String(token.data));
                })
                .catch(() => {});
        });
        return () => {
            sub.remove();
            rotation.remove();
        };
    }, []);
    return (
        <Tabs
            screenOptions={({ route }) => ({
                headerStyle: { backgroundColor: colors.surface },
                headerTintColor: "white",
                tabBarStyle: { backgroundColor: colors.surface },
                tabBarActiveTintColor: "#98b4ff",
                tabBarInactiveTintColor: colors.muted,
                tabBarIcon: ({ color }) => (
                    <Text style={{ color, fontSize: 20 }}>
                        {(
                            {
                                index: "⌂",
                                saved: "♡",
                                sell: "＋",
                                account: "◎",
                            } as Record<string, string>
                        )[route.name] ?? "•"}
                    </Text>
                ),
            })}
        >
            <Tabs.Screen
                name="index"
                options={{ title: "Explore", headerTitle: "CROWD" }}
            />
            <Tabs.Screen name="saved" options={{ title: "Saved" }} />
            <Tabs.Screen
                name="sell"
                options={{ title: "Sell", href: practice ? null : undefined }}
            />
            <Tabs.Screen name="account" options={{ title: "Account" }} />
            <Tabs.Screen
                name="auction"
                options={{ title: "Auction", href: null }}
            />
        </Tabs>
    );
}
