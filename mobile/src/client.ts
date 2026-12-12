import { discovery } from "../shared/discovery";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

export const base = (
    process.env.EXPO_PUBLIC_API_URL ??
    (Platform.OS === "android"
        ? "http://10.0.2.2:8088"
        : "http://127.0.0.1:8088")
).replace(/\/$/, "");
if (
    !base.startsWith("https://") &&
    !(
        __DEV__ &&
        /^http:\/\/(localhost|127\.0\.0\.1|10\.0\.2\.2):\d+$/.test(base)
    )
) {
    throw new Error("Configure EXPO_PUBLIC_API_URL with an HTTPS origin.");
}
export const practice = process.env.EXPO_PUBLIC_PRACTICE === "true";
const key = "crowd." + base.replace(/[^A-Za-z0-9]/g, "_");
export const deviceKey = key + ".push";
export const session = () => SecureStore.getItemAsync(key);
export const saveSession = (value: string) => {
    discovery.reset();
    return value
        ? SecureStore.setItemAsync(key, value)
        : SecureStore.deleteItemAsync(key);
};
export const image = (url: string) =>
    url?.startsWith("/practice/") || url?.startsWith("/v1/media/photos/")
        ? base + url
        : url;
export const money = (v: number) =>
    new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
    }).format(v / 100);
export const message = (e: unknown) =>
    e instanceof Error ? e.message : "Please try again.";
export type Lot = {
    id: string;
    title: string;
    category: string;
    description: string;
    image_urls: string[];
    city: string;
    status: string;
    end_at: string;
    start_at: string;
    starting_price_paise: number;
    current_bid_paise: number | null;
    next_minimum_paise: number | null;
};
export type Order = {
    id: string;
    status: string;
    total_paise: number;
    is_buyer: boolean;
    auction_id: string;
};
export class ApiError extends Error {
    constructor(
        public status: number,
        detail: string,
    ) {
        super(detail);
    }
}
export async function api<T>(
    path: string,
    method = "GET",
    data?: unknown,
    retry?: string,
): Promise<T> {
    const token = await session();
    const headers: Record<string, string> = {
        "Content-Type": "application/json",
    };
    if (data instanceof FormData) delete headers["Content-Type"];
    if (token) headers.Authorization = "Bearer " + token;
    if (retry) headers["Idempotency-Key"] = retry;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 15000);
    try {
        const res = await fetch(base + "/v1/" + path, {
            method,
            headers,
            body:
                data instanceof FormData
                    ? data
                    : data
                      ? JSON.stringify(data)
                      : undefined,
            signal: controller.signal,
        });
        if (res.status === 401 && token && token === (await session()))
            await saveSession("");
        if (res.status === 204) return undefined as T;
        const result = await res.json();
        if (!res.ok)
            throw new ApiError(
                res.status,
                res.status === 401
                    ? "Sign in again under Account."
                    : (result.error?.message ??
                          (typeof result.detail === "string"
                              ? result.detail
                              : "Review your details and try again.")),
            );
        return result as T;
    } finally {
        clearTimeout(deadline);
    }
}
