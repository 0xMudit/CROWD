# Screenshot notes

The marketplace and seller profile are signed-out captures using public practice data. Prices, stock, countdowns and counts change over time.

The two mobile captures show [Browse](../../mobile/src/Browse.tsx) and [Auction](../../mobile/src/app/auction.tsx) in the React Native client, exported with Expo SDK 58 for web at 412 × 915. They use the public catalog. In a temporary preview build the secure session returned a guest, notification setup was skipped and the tab bar gained extra space for browser fonts. These images demonstrate the screens. They do not verify native capabilities such as push delivery or secure storage.

The [assembly manifest](../../deploy/vercel/sources.json) includes these four files under `web/public/screens`. GitHub and the [project tour](https://crowd-sand.vercel.app/docs) use the same captures.
