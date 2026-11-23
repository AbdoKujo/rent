import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "local.rent.app",
  appName: "rent",
  webDir: "dist",
  plugins: {
    // the engine calls CapacitorHttp itself (env.ts); the page's own fetch stays the WebView's
    CapacitorHttp: { enabled: false },
    // one cookie jar for the WebView and native requests: a site's session (La Carte des Colocs' CSRF) and anti-bot
    // passes set in a WebView go with the native requests
    CapacitorCookies: { enabled: true },
  },
};

export default config;
