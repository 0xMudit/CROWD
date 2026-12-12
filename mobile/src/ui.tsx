import {
    Pressable,
    Text,
    TextInput,
    ScrollView,
    StyleSheet,
    type TextInputProps,
} from "react-native";
import type { ReactNode } from "react";

export const colors = {
    background: "#000",
    surface: "#18191f",
    primary: "#275bea",
    text: "#fff",
    muted: "#c6cadd",
};
export const styles = StyleSheet.create({
    card: {
        padding: 16,
        gap: 12,
        borderRadius: 20,
        backgroundColor: colors.surface,
    },
    title: { fontSize: 23, fontWeight: "700", color: colors.text },
    text: { fontSize: 16, color: colors.muted },
    photo: {
        width: "100%",
        aspectRatio: 1.4,
        borderRadius: 16,
        backgroundColor: "#262c37",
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
    title,
    onPress,
    disabled = false,
}: {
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
                backgroundColor: colors.primary,
                opacity: disabled || pressed ? 0.55 : 1,
                borderRadius: 21,
                minHeight: 48,
                padding: 13,
            })}
        >
            <Text
                style={{
                    color: "white",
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
        <TextInput
            placeholder={placeholder}
            accessibilityLabel={placeholder}
            placeholderTextColor="#aeb6cf"
            style={{
                backgroundColor: "#202431",
                color: "white",
                padding: 14,
                borderRadius: 14,
                minHeight: 48,
            }}
            {...props}
        />
    );
}
export function Notice({ value }: { value: string }) {
    return value ? (
        <Text accessibilityLiveRegion="polite" style={styles.text}>
            {value}
        </Text>
    ) : null;
}
