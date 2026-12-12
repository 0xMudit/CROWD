// Launch against the guest-only stack using USB or an Android emulator.
const { execFileSync } = require("node:child_process");
const { resolve } = require("node:path");

async function launch() {
    const origin = "http://127.0.0.1:8089";
    const ready = await fetch(origin + "/health/ready", {
        signal: AbortSignal.timeout(5000),
    }).catch(() => null);
    if (!ready?.ok) throw new Error("Start the local practice stack on port 8089 first.");
    const devices = execFileSync("adb", ["devices"], { encoding: "utf8" })
        .split("\n").filter(line => /\sdevice\s*$/.test(line));
    if (devices.length !== 1) throw new Error("Connect one authorized Android device or launch one emulator.");
    for (const port of ["8089", "8081"]) {
        execFileSync("adb", ["reverse", "tcp:" + port, "tcp:" + port], { stdio: "inherit" });
    }
    execFileSync(process.execPath, [resolve(__dirname, "../node_modules/expo/bin/cli"), "run:android", "--port", "8081"], {
        stdio: "inherit",
        env: { ...process.env, EXPO_PUBLIC_PRACTICE: "true", EXPO_PUBLIC_API_URL: origin },
    });
}
launch().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
});
