import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { api, deviceKey } from "./client";

export async function register(token: string) {
    const previous = await SecureStore.getItemAsync(deviceKey);
    const { id } = await api<{ id: string }>("me/push-devices", "POST", {
        platform: Platform.OS,
        device_token: token,
    });
    await SecureStore.setItemAsync(deviceKey, id);
    if (previous && previous !== id)
        await api("me/push-devices/" + previous, "DELETE");
}
