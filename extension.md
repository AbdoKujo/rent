# Installing the rent browser extension

The extension sends your applications and replies **from your own browser**, where you are
already logged in to Leboncoin, PAP, La Carte des Colocs, Lokaviz and Crous. The rent server never
gets your platform passwords; when a captcha or a login page shows up, the tab comes to the front
and waits for you.

The code is in the [`extension/`](extension/) folder. It works in **Chrome, Edge, Brave, Opera**
(Chromium) and **Firefox** (128 or newer).

| Browser | Quick install (for you) | Survives a browser restart? | Permanent / for other people |
|---|---|---|---|
| Chrome, Brave, Opera | *Load unpacked* | ✅ yes | Chrome Web Store (unlisted) |
| Edge | *Load unpacked* | ✅ yes | Edge Add-ons store (free) |
| Firefox | *Load Temporary Add-on* | ❌ no, removed when Firefox closes | Signed by Mozilla (free, unlisted, a few minutes) |

---

## Chrome, Edge, Brave, Opera

### Install (stays installed)

1. Open the extensions page:
   - Chrome / Brave / Opera: `chrome://extensions`
   - Edge: `edge://extensions`
2. Turn on **Developer mode** (top right in Chrome, left side in Edge).
3. Click **Load unpacked** and pick the **`extension`** folder (the one that contains `manifest.json`),
   e.g. `C:\Workspace\rent\extension`.
4. Pin it: puzzle-piece icon in the toolbar → pin **rent**.

It stays installed after restarts. Chrome may show "Disable developer mode extensions" when it
starts: click **Keep** (or close the bubble). Don't move or delete the `extension` folder: the browser
loads it from there.

**After the code changes** (`git pull`, an update): open the extensions page and click the
**reload ⟳** icon on the rent card, then reload the rent dashboard tab.

### Permanent, for other people: the stores

Load unpacked is fine for you. To give the extension to others without Developer mode, publish it:

1. Make a zip **of the contents** of the folder (`manifest.json` must be at the root of the zip):
   ```powershell
   Compress-Archive -Path extension\* -DestinationPath rent-extension.zip -Force
   ```
2. - **Chrome Web Store**: create a developer account at <https://chrome.google.com/webstore/devconsole>
     (one-time 5 $ fee), *New item* → upload the zip → visibility **Unlisted** (only people with the
     link can install it) → submit for review (usually a few days).
   - **Edge Add-ons** (free): <https://partner.microsoft.com/dashboard/microsoftedge> → *Create new
     extension* → upload the same zip.
3. Each new version: raise `"version"` in `extension/manifest.json`, zip again, upload.

(Chrome on Windows refuses `.crx` files that don't come from the Web Store, so the store, or Load
unpacked, are the only two ways.)

---

## Firefox

### Quick install (temporary: until Firefox closes)

1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on…**.
3. Pick **`extension/manifest.json`** (e.g. `C:\Workspace\rent\extension\manifest.json`).
4. Pin it: puzzle-piece icon → ⚙ next to rent → **Pin to Toolbar**.

Firefox removes temporary add-ons when it closes: after a restart, do steps 1-3 again. Your pairing
and saved logins are **kept** (the add-on has a fixed ID), so you don't need to pair again.
**After the code changes**: `about:debugging` → **Reload** on the rent card.

### Permanent install: signed by Mozilla (free, recommended)

Release Firefox only installs add-ons signed by Mozilla. An **unlisted** signature is free, automatic
(no public page, no review queue in most cases) and gives you an `.xpi` that stays installed.

1. Create a free account on <https://addons.mozilla.org> (AMO).
2. Get API keys: <https://addons.mozilla.org/developers/addon/api/key/> → **Generate new credentials**
   (a *JWT issuer* and a *JWT secret*). Keep them private.
3. In the project folder, sign:
   ```powershell
   npx web-ext sign --source-dir extension --channel unlisted `
     --api-key "user:12345678:123" --api-secret "your-jwt-secret"
   ```
   After a minute or two the signed file appears in `web-ext-artifacts\` (e.g. `rent_apply_from_your_browser-0.1.0.xpi`).
4. Install it: `about:addons` → ⚙ (gear) → **Install Add-on From File…** → pick the `.xpi` → **Add**.
5. If you had the temporary version loaded, remove it first in `about:debugging` (same ID).

**Updates**: raise `"version"` in `extension/manifest.json` (e.g. `0.1.0` → `0.1.1`; Mozilla never
signs the same version twice), sign again, install the new `.xpi` over the old one.

### Alternative without signing (Developer Edition / Nightly only)

Firefox **Developer Edition**, **Nightly** and **ESR** can run unsigned add-ons permanently:

1. `about:config` → `xpinstall.signatures.required` → **false**.
2. Build the package: `npx web-ext build --source-dir extension` → `web-ext-artifacts\*.zip`.
3. `about:addons` → ⚙ → **Install Add-on From File…** → pick the zip.

(Normal Firefox ignores that setting: use the signed version.)

### Firefox permissions

Firefox asks before letting an add-on act on websites. When you connect the extension it asks to
access the rental sites and your rent server: click **Allow**. If you said no, or if the rent popup
shows **"Allow on the rental sites"**, click that button. You can also check
`about:addons` → rent → **Permissions** and turn on every site.

---

## Connect it to your rent account

1. In rent: **Settings → Browser extension → Get a pairing code** (valid 10 minutes, works once).
2. Click the **rent** icon in the toolbar: the address and the code fill themselves (the rent tab
   must be the active tab). Click **Connect this browser**.
   - On `localhost` a green **Connect this browser** button appears directly in the dashboard: one click.
3. The popup shows **connected**, and Settings lists your browser as **online**.

Then:

- **Log in to the platforms** in this browser as you normally do. *Settings → Browser extension →
  Check now* opens each site for a few seconds in background tabs and shows **logged in / logged out**.
- Optional: **save a login in the extension** (rent icon → *Save a login…*) so it can log you back in
  by itself when a site logs you out. It stays in this browser; the rent server never receives it.
- Do a **Test run** on each platform first (Applications → an application → *Test run*): it opens the
  listing and fills the form **without sending**.

## Good to know

- Your **browser must be open** for anything to be sent; jobs wait (status *queued*) otherwise.
- Platforms are handled **in parallel, one at a time each**, with a short pause between two sends on
  the same platform.
- Tabs open in the background by default (Settings → Browser extension → *Open listings in background tabs*).
- Captcha or login page: the tab comes to the front with a banner, you get a notification; solve it,
  the extension carries on.
- Several browsers can be paired (laptop + desktop): a job is only ever taken by one of them.
- To remove it: uninstall the extension **and** click 🗑 next to the browser in
  *Settings → Browser extension* (this revokes its access).

## Troubleshooting

| You see | Do |
|---|---|
| Popup: *not connected* | Pair again (Settings → Browser extension → Get a pairing code). The device may have been removed. |
| Popup: *Allow on the rental sites* | Click it and accept (Firefox). |
| Applications stay *queued* | The browser is closed, the extension was removed (Firefox temporary add-on after a restart), or sending is paused (red switch at the top). |
| *browser offline* in the dashboard | Open the browser; the extension checks in about once a minute. |
| A platform reads or sends wrongly | Tell the rent admin: the extension sends a text-free outline of the page layout to `backend/data/debug/` to fix its selectors. |
| Firefox: the add-on disappeared | It was a temporary install: load it again, or install the signed `.xpi`. |
