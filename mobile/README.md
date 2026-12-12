# CROWD for Android and iOS

## Local Android practice build

Start the guest stack on localhost port 8089. Install dependencies with npm ci in mobile. Use the Android SDK, Java 17 and one authorized USB device with debugging enabled or one running emulator. Stop any existing Metro server on port 8081 before switching between practice and seller modes. Run npm run android:practice in mobile. The launcher checks the API, forwards ports 8089 and 8081 with adb, then builds and opens the debug client. Keep Metro running. Open Account and choose Join practice auction. Guest bids and checkout are simulated. Disconnect USB after the session.

## Other environments

Use Node 24 and run `npm ci` inside mobile. The Expo Router entry point is src/app. Copy no server secrets into EXPO_PUBLIC variables.

| Environment | EXPO_PUBLIC_API_URL | EXPO_PUBLIC_PRACTICE |
|---|---|---|
| Android emulator private studio | http://10.0.2.2:8088 | false |
| Android emulator guest | http://10.0.2.2:8089 | true |
| iOS simulator guest on a Mac hosting the API | http://127.0.0.1:8089 | true |
| Physical device | Reachable HTTPS origin | Match the selected backend |

Use .env.local and restart Metro when changing origins. Set a reachable TLS endpoint for release builds. The local Windows stacks bind only to loopback. Do not expose the development API publicly. On Android with adb reverse, use 127.0.0.1 and forward the selected port.

Install an Android SDK emulator or use an iOS simulator with Xcode on macOS. Run `npx expo start` then choose a compatible development client. For a signed development client, configure the project in EAS and use `npx eas-cli@latest build --profile development --platform android` or substitute ios. Provision FCM and APNs credentials, SNS platform ARNs and native notification permissions separately. Push requires a physical device with a compatible native build. Account controls enable device registration and per-category preferences. A notification opens a validated auction ID or the authenticated Account view. Use crowd://auction?id=UUID for direct links.

Sign in under Account using an existing verified account. For private local selling, use the generated studio credentials from the repository root. The private beta provides persistent local uploads. Hosted environments require the approved media service. Choose up to ten photos and tap a thumbnail to change the cover or remove a photo. The guest preview supports bidding and simulated checkout only. Sessions are scoped to the API origin in SecureStore.

Before distribution, exercise offline retry with the same idempotency key, stale minimum and deadline, outbid refresh, foreground recovery, notification permission denial, token rotation, shared-device logout and both signed platform builds. TypeScript and lint are static checks only.
