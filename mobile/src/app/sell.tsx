import { useState } from "react";
import { Image, Text, View } from "react-native";
import * as Picker from "expo-image-picker";
import { Action, Notice, Screen, Field, styles } from "../ui";
import { api, ApiError, message, money, practice, type Lot } from "../client";

async function upload(photo: Picker.ImagePickerAsset) {
    const mime = photo.mimeType ?? "image/jpeg";
    const filename = "listing." + mime.split("/")[1];
    if (!photo.fileSize)
        throw new Error("Choose a photo with a known file size.");
    const form = await api<{
        fields: Record<string, string>;
        url: string;
        key: string;
    }>("media/uploads", "POST", { filename, mime, size: photo.fileSize });
    const data = new FormData();
    Object.entries(form.fields).forEach(([key, value]) =>
        data.append(key, value),
    );
    data.append("file", {
        uri: photo.uri,
        name: filename,
        type: mime,
    } as unknown as Blob);
    const res = await fetch(form.url, { method: "POST", body: data });
    if (!res.ok) throw new Error("Could not upload image.");
    for (let i = 0; i < 30; i++) {
        try {
            return (
                await api<{ url: string }>("media/approve", "POST", {
                    key: form.key,
                })
            ).url;
        } catch (e) {
            if (!(e instanceof ApiError) || e.status !== 409) throw e;
            await new Promise((r) => setTimeout(r, 3000));
        }
    }
    throw new Error("Scan timed out. Try again.");
}

const blank = {
    title: "",
    description: "",
    category: "art",
    city: "",
    pincode: "",
    rupees: "",
    url: "",
};
export default function Sell() {
    const [fields, update] = useState(blank);
    const [draft, setDraft] = useState<Lot>();
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState("");
    if (practice)
        return (
            <Screen>
                <Notice value="Guest auctions are buyer-only." />
            </Screen>
        );
    async function choose() {
        try {
            if (!(await Picker.requestMediaLibraryPermissionsAsync()).granted)
                throw new Error("Allow photo access in device settings.");
            const result = await Picker.launchImageLibraryAsync({
                mediaTypes: ["images"],
            });
            if (result.canceled) return;
            setBusy(true);
            setNotice("Checking photo…");
            const url = await upload(result.assets[0]);
            update({ ...fields, url });
            setNotice("Photo approved.");
        } catch (e) {
            setNotice(message(e));
        } finally {
            setBusy(false);
        }
    }
    async function submit() {
        setBusy(true);
        setNotice("");
        try {
            if (draft) {
                await api("auctions/" + draft.id + "/publish", "POST");
                setDraft(undefined);
                update(blank);
                setNotice("Published. Your auction ends in 24 hours.");
            } else {
                const { rupees, url, ...details } = fields;
                if (
                    !/^\d{1,8}(\.\d{1,2})?$/.test(rupees) ||
                    !url.startsWith("https://")
                )
                    throw new Error("Enter a rupee price and HTTPS image.");
                const body = {
                    ...details,
                    category: fields.category.toLowerCase(),
                    starting_price_paise: Math.round(Number(rupees) * 100),
                    condition: "good",
                    image_urls: [url],
                    end_at: new Date(Date.now() + 86400000).toISOString(),
                };
                setDraft(await api<Lot>("auctions", "POST", body));
            }
        } catch (e) {
            setNotice(message(e));
        } finally {
            setBusy(false);
        }
    }
    return (
        <Screen>
            <Notice value={notice} />
            {draft ? (
                <View style={styles.card}>
                    <Text style={styles.title}>
                        {draft.title} · {money(draft.starting_price_paise)}
                    </Text>
                    <Text style={styles.text}>
                        {draft.description} · {draft.city} · Ends{" "}
                        {new Date(draft.end_at).toLocaleString()}
                    </Text>
                    <Action
                        title="Keep draft and start another"
                        disabled={busy}
                        onPress={() => {
                            update(blank);
                            setDraft(undefined);
                        }}
                    />
                </View>
            ) : (
                <>
                    <Text style={styles.text}>
                        Verified sellers · Good condition · 24 hours · Free
                        shipping
                    </Text>
                    {(Object.keys(blank) as (keyof typeof blank)[]).map(
                        (key) => (
                            <Field
                                key={key}
                                editable={!busy}
                                placeholder={
                                    key === "url" ? "Approved photo URL" : key
                                }
                                value={fields[key]}
                                onChangeText={(text) =>
                                    update({ ...fields, [key]: text })
                                }
                            />
                        ),
                    )}
                    <Action
                        disabled={busy}
                        title="Choose photo for review"
                        onPress={() => void choose()}
                    />
                </>
            )}
            {fields.url.startsWith("https://") && (
                <Image
                    source={{ uri: fields.url }}
                    style={styles.photo}
                    accessibilityLabel="Listing preview"
                />
            )}
            <Action
                disabled={busy}
                title={draft ? "Publish auction" : "Save draft and preview"}
                onPress={() => void submit()}
            />
        </Screen>
    );
}
