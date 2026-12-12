import { Insights } from "../Intelligence";
import { Forecast } from "../Suggestions";
import { useState } from "react";
import { Text } from "react-native";
import * as Picker from "expo-image-picker";
import {
    Card,
    Badge,
    Action,
    Notice,
    Screen,
    Field,
    styles,
    PhotoGallery,
} from "../ui";
import { api, ApiError, message, money, practice, type Lot } from "../client";

async function upload(photo: Picker.ImagePickerAsset) {
    const mime = photo.mimeType ?? "image/jpeg";
    const filename = "listing." + mime.split("/")[1];
    if (!photo.fileSize)
        throw new Error("Choose a photo with a known file size.");
    const form = await api<{
        local?: boolean;
        fields: Record<string, string>;
        url: string;
        key: string;
    }>("media/uploads", "POST", { filename, mime, size: photo.fileSize });
    const data = new FormData();
    Object.entries(form.fields ?? {}).forEach(([key, value]) =>
        data.append(key, value),
    );
    data.append("file", {
        uri: photo.uri,
        name: filename,
        type: mime,
    } as unknown as Blob);
    if (form.local)
        return (await api<{ url: string }>("media/local", "POST", data)).url;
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
};
export default function Sell() {
    const [photos, setPhotos] = useState<string[]>([]);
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
            setBusy(true);
            if (!(await Picker.requestMediaLibraryPermissionsAsync()).granted)
                throw new Error("Allow photo access in device settings.");
            const result = await Picker.launchImageLibraryAsync({
                mediaTypes: ["images"],
                allowsMultipleSelection: true,
                selectionLimit: 10 - photos.length,
            });
            if (result.canceled) return;
            if (result.assets.length + photos.length > 10)
                throw new Error("Choose up to ten photos.");
            for (const [index, asset] of result.assets.entries()) {
                setNotice(
                    "Checking photo " +
                        (index + 1) +
                        " of " +
                        result.assets.length,
                );
                const url = await upload(asset);
                setPhotos((previous) =>
                    previous.includes(url) ? previous : [...previous, url],
                );
            }
            setNotice("Photos ready. Tap a photo to preview.");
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
                setPhotos([]);
                setNotice("Published. Your auction ends in 24 hours.");
            } else {
                const { rupees, ...details } = fields;
                if (!/^\d{1,8}(\.\d{1,2})?$/.test(rupees) || !photos.length)
                    throw new Error(
                        "Enter a rupee price and choose at least one photo.",
                    );
                const body = {
                    ...details,
                    category: fields.category.toLowerCase(),
                    starting_price_paise: Math.round(Number(rupees) * 100),
                    condition: "good",
                    image_urls: photos,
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
            {!draft && <Insights />}
            <Notice value={notice} />
            {draft ? (
                <Card>
                    <Badge value="Draft" />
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
                            setPhotos([]);
                            setDraft(undefined);
                        }}
                    />
                </Card>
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
                                    {
                                        title: "Listing title",
                                        description:
                                            "Description (20+ characters)",
                                        category: "Category",
                                        city: "City",
                                        pincode: "PIN code",
                                        rupees: "Starting price in INR",
                                    }[key]
                                }
                                keyboardType={
                                    key === "rupees"
                                        ? "decimal-pad"
                                        : key === "pincode"
                                          ? "number-pad"
                                          : "default"
                                }
                                multiline={key === "description"}
                                value={fields[key]}
                                onChangeText={(text) =>
                                    update({ ...fields, [key]: text })
                                }
                            />
                        ),
                    )}
                    <Forecast
                        key={fields.category + ":" + fields.rupees}
                        category={fields.category}
                        rupees={fields.rupees}
                    />
                    <Action
                        disabled={busy || photos.length >= 10}
                        title={"Add photos · " + photos.length + "/10"}
                        onPress={() => void choose()}
                    />
                </>
            )}
            <PhotoGallery
                title={fields.title || "Listing"}
                urls={photos}
                update={draft || busy ? undefined : setPhotos}
            />
            <Action
                disabled={busy}
                title={draft ? "Publish auction" : "Save draft and preview"}
                onPress={() => void submit()}
            />
        </Screen>
    );
}
