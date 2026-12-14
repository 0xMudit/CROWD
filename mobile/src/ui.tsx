import {
    Modal,
    Image,
    View,
    Pressable,
    Text,
    TextInput,
    ScrollView,
    StyleSheet,
    type TextInputProps,
} from "react-native";
import { image } from "./client";
import { useState, type ReactNode } from "react";

export const colors = {
    background: "#000000",
    surface: "#161616",
    primary: "#ffffff",
    text: "#fff",
    muted: "#c9c9c9",
};
export const styles = StyleSheet.create({
    heading: {
        fontSize: 32,
        fontWeight: "700",
        letterSpacing: -1.1,
        color: "#ffffff",
    },
    spotlight: {
        padding: 20,
        gap: 10,
        borderRadius: 12,
        borderWidth: 1,
        borderColor: "#333333",
        backgroundColor: "#141414",
    },
    cover: {
        width: "100%",
        height: 184,
        borderRadius: 12,
        backgroundColor: "#272727",
    },
    kicker: {
        fontSize: 12,
        letterSpacing: 1.4,
        fontWeight: "700",
        textTransform: "uppercase",
        color: "#e5e5e5",
    },
    footnote: { fontSize: 13, lineHeight: 19, color: "#cccccc" },
    card: {
        padding: 16,
        gap: 12,
        borderRadius: 12,
        backgroundColor: colors.surface,
        borderColor: "#353535",
        borderWidth: 1,
    },
    title: { fontSize: 23, fontWeight: "700", color: colors.text },
    text: { fontSize: 16, color: colors.muted },
    photo: {
        width: "100%",
        aspectRatio: 1.4,
        borderRadius: 12,
        backgroundColor: "#242424",
    },
});
export function Screen({ children }: { children: ReactNode }) {
    return (
        <ScrollView
            keyboardShouldPersistTaps="handled"
            style={{ backgroundColor: colors.background }}
            contentContainerStyle={{ gap: 14, padding: 16, paddingBottom: 60 }}
        >
            {children}
        </ScrollView>
    );
}
export function Action({
    variant = "default",
    title,
    onPress,
    disabled = false,
}: {
    variant?: "default" | "outline" | "destructive";
    title: string;
    onPress: () => void;
    disabled?: boolean;
}) {
    return (
        <Pressable
            disabled={disabled}
            accessibilityRole="button"
            accessibilityLabel={title}
            onPress={onPress}
            style={({ pressed }) => ({
                backgroundColor:
                    variant === "destructive"
                        ? "#832932"
                        : variant === "outline"
                          ? colors.surface
                          : colors.primary,
                borderWidth: 1,
                borderColor: variant === "outline" ? "#505050" : "transparent",
                opacity: disabled || pressed ? 0.55 : 1,
                borderRadius: 12,
                minHeight: 48,
                padding: 13,
            })}
        >
            <Text
                style={{
                    color: variant === "default" ? colors.background : colors.text,
                    textAlign: "center",
                    fontWeight: "700",
                }}
            >
                {title}
            </Text>
        </Pressable>
    );
}
export function Field({ placeholder, ...props }: TextInputProps) {
    return (
        <View style={{ gap: 6 }}>
            <Text
                style={{ color: colors.muted, fontSize: 14, fontWeight: "600" }}
            >
                {placeholder}
            </Text>
            <TextInput
                placeholder={placeholder}
                accessibilityLabel={placeholder}
                placeholderTextColor="#bbbbbb"
                style={{
                    backgroundColor: "#252525",
                    color: "white",
                    padding: 14,
                    borderRadius: 12,
                    minHeight: 48,
                }}
                {...props}
            />
        </View>
    );
}
export function Notice({ value }: { value: string }) {
    return value ? (
        <Text accessibilityLiveRegion="polite" style={styles.text}>
            {value}
        </Text>
    ) : null;
}

export function PhotoGallery({
    urls,
    title,
    update,
}: {
    urls: string[];
    title: string;
    update?: (next: string[]) => void;
}) {
    const [selection, select] = useState<string>();
    if (!urls.length) return null;
    const current = selection && urls.includes(selection) ? selection : urls[0];
    return (
        <View style={{ gap: 10 }}>
            <Image
                style={styles.photo}
                resizeMode="contain"
                source={{ uri: image(current) }}
                accessibilityLabel={
                    title + " photo " + (urls.indexOf(current) + 1)
                }
            />
            {urls.length > 1 && (
                <ScrollView horizontal contentContainerStyle={{ gap: 10 }}>
                    {urls.map((url, index) => (
                        <Pressable
                            key={url + index}
                            accessibilityRole="button"
                            accessibilityLabel={"View photo " + (index + 1)}
                            accessibilityState={{ selected: current === url }}
                            onPress={() => select(url)}
                        >
                            <Image
                                source={{ uri: image(url) }}
                                style={{
                                    width: 72,
                                    height: 72,
                                    borderRadius: 12,
                                    borderWidth: 2,
                                    borderColor:
                                        current === url
                                            ? "#ffffff"
                                            : "transparent",
                                }}
                            />
                        </Pressable>
                    ))}
                </ScrollView>
            )}
            {update && (
                <>
                    <Action
                        variant="outline"
                        title={
                            urls[0] === current ? "Cover photo" : "Set as cover"
                        }
                        disabled={urls[0] === current}
                        onPress={() =>
                            update([
                                current,
                                ...urls.filter((url) => url !== current),
                            ])
                        }
                    />
                    <Action
                        variant="destructive"
                        title="Remove selected photo"
                        onPress={() => {
                            update(urls.filter((url) => url !== current));
                            select(undefined);
                        }}
                    />
                </>
            )}
        </View>
    );
}

export function Card({ children }: { children: ReactNode }) {
    return <View style={styles.card}>{children}</View>;
}

export function Badge({ value }: { value: string }) {
    return (
        <Text
            style={{
                alignSelf: "flex-start",
                borderRadius: 12,
                backgroundColor: "#141414",
                color: "#eeeeee",
                paddingHorizontal: 12,
                paddingVertical: 5,
                fontWeight: "600",
            }}
        >
            {value}
        </Text>
    );
}

export function ConfirmDialog({
    title,
    detail,
    disabled,
    onConfirm,
    onDismiss,
}: {
    title: string;
    detail: string;
    disabled: boolean;
    onConfirm: () => void;
    onDismiss: () => void;
}) {
    return (
        <Modal transparent animationType="fade" onRequestClose={onDismiss}>
            <View
                accessibilityViewIsModal
                style={{
                    flex: 1,
                    backgroundColor: "#000b",
                    justifyContent: "center",
                    padding: 24,
                }}
            >
                <Card>
                    <Text accessibilityRole="header" style={styles.title}>
                        {title}
                    </Text>
                    <Text style={styles.text}>{detail}</Text>
                    <Action
                        title="Confirm bid"
                        disabled={disabled}
                        onPress={onConfirm}
                    />
                    <Action
                        variant="outline"
                        title="Cancel"
                        onPress={onDismiss}
                    />
                </Card>
            </View>
        </Modal>
    );
}
