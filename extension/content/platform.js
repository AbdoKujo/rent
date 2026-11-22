// rent: runs on the rental platforms' pages (in your own browser session).
//
// idle  : just notices whether you're logged in and tells rent (so it can warn you when you're not)
// check : opened by rent in a background tab to check your login, closes right after
// job   : opened by rent to send an application: open contact form -> fill -> send -> confirm.
//         Captcha or login page -> banner + wait for you -> continue. Pages may reload in between:
//         the background remembers the step ("phase") and this script resumes from it.
//
// Selectors are text-based ("Envoyer un message", "Contacter"...) so small layout changes don't break them.

(function () {
  if (window.top !== window || window.__rentLoaded) return;
  window.__rentLoaded = true;

  const WAIT_USER_MS = 11 * 60 * 1000;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const norm = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[’']/g, "'").toLowerCase().replace(/\s+/g, " ").trim();
  const bodyText = () => norm(document.body ? document.body.innerText : "");

  const ask = (msg) => new Promise((resolve) => {
    try { chrome.runtime.sendMessage(msg, (r) => { void chrome.runtime.lastError; resolve(r || {}); }); }
    catch (_) { resolve({}); }
  });

  function visible(el) {
    if (!el || !el.isConnected) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const st = getComputedStyle(el);
    return st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0.05;
  }

  function labelOf(el) {
    return norm([el.innerText, el.value, el.getAttribute("aria-label"), el.title, el.getAttribute("data-qa-id")].filter(Boolean).join(" "));
  }

  /** First visible, enabled clickable whose text matches one of the (accent-free) regexes, in order. */
  function findByText(patterns, selector = "button, a, [role=button], input[type=submit], input[type=button]") {
    const els = [...document.querySelectorAll(selector)].filter((el) => visible(el) && !el.disabled && el.getAttribute("aria-disabled") !== "true");
    for (const p of patterns) {
      const rx = new RegExp(p, "i");
      const hit = els.find((el) => { const t = labelOf(el); return t && t.length < 80 && rx.test(t); });
      if (hit) return hit;
    }
    return null;
  }

  async function waitFor(fn, timeoutMs, everyMs = 400, onTick) {
    const end = Date.now() + timeoutMs;
    let lastTick = Date.now();
    while (Date.now() < end) {
      try { const v = fn(); if (v) return v; } catch (_) { /* page changing */ }
      if (onTick && Date.now() - lastTick > 60000) { lastTick = Date.now(); onTick(); }
      await sleep(everyMs);
    }
    return null;
  }

  /** Set a value so React/Vue/Angular forms notice it. */
  function setValue(el, value) {
    el.focus();
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  }

  // ---------------------------------------------------------------- page state

  function captchaPresent() {
    const frames = [...document.querySelectorAll("iframe")].filter(visible);
    if (frames.some((f) => /captcha-delivery\.com|geo\.captcha|challenges\.cloudflare\.com|hcaptcha\.com/.test(f.src))) return true;
    if (frames.some((f) => /recaptcha\/(api2|enterprise)\/(bframe|anchor)/.test(f.src) && !/size=invisible/.test(f.src) && f.getBoundingClientRect().height > 60)) return true;
    if (document.querySelector("#challenge-form, #challenge-running, #cf-challenge-running, .cf-turnstile, #ddv1-captcha-container")) return true;
    const title = norm(document.title);
    if (/just a moment|attention required|un instant|verification|vous avez ete bloque|access denied/.test(title)) return true;
    // Anubis (Lokaviz) is a proof-of-work: it solves itself in a real browser, just wait
    return false;
  }
  const anubisRunning = () => /anubis|not a bot|pas un robot|oh non/.test(norm(document.title));

  const passwordVisible = () => [...document.querySelectorAll("input[type=password]")].some(visible);

  function loginPageByUrl() {
    const h = location.hostname;
    if (h === "messervices.etudiant.gouv.fr") return true; // MSE: you get sent back once logged in
    if (h.startsWith("auth.") || h.startsWith("login.")) return true;
    return /\/(login|connexion|sign_in|signin|users\/sign_in|identification)(\/|$|\?)/i.test(location.pathname);
  }
  const onLoginPage = () => passwordVisible() || loginPageByUrl();

  function genericLoginState() {
    const login = findByText(["^se connecter$", "^connexion$", "^me connecter$", "^s'identifier$", "^log ?in$", "^sign ?in$", "^se connecter / s'inscrire$", "^connexion / inscription$"]);
    const account = findByText(["^mon compte$", "deconnexion", "se deconnecter", "^mon espace", "^mes messages$", "^messages$", "^mon profil", "^mes annonces$", "^mes favoris$"]);
    if (account && !login) return "connected";
    if (login && !account) return "logged_out";
    return null;
  }

  function loginState() {
    if (captchaPresent()) return "captcha";
    if (onLoginPage()) return "logged_out";
    return genericLoginState();
  }

  // The site's server refuses the page because the cookies this browser sends are too big (Apache: "Size of a
  // request header field exceeds server limit", nginx: "Request Header Or Cookie Too Large", or a 431 answer).
  const HEADERS_RX = /size of a request header field exceeds|request header or cookie too large|request header fields? too large|cookie too large/;
  function headersTooBig() {
    let status = 0;
    try { status = performance.getEntriesByType("navigation")[0].responseStatus || 0; } catch (_) { /* not told */ }
    if (status === 431) return true;
    if (status && ![400, 413, 494].includes(status)) return false;
    const text = bodyText();
    return text.length < 1500 && HEADERS_RX.test(`${norm(document.title)} ${text}`);
  }

  /** True when the cookies were cleaned and the page is loading again (stop here); false when rent can't repair it. */
  async function fixCookies(label) {
    const r = await ask({ type: "cookies_too_big" });
    if (!r.fixed) {
      banner(`${label} refuses your browser: its cookies are too big. Clear this site's cookies (padlock in the address bar), then reload.`, "bad");
      return false;
    }
    banner(`${label} refused your browser: its cookies were too big. rent removed ${r.everything ? "them" : "the biggest ones"}, reloading…`, "warn");
    await sleep(1500);
    location.replace(location.href.split("#")[0]); // a plain new visit: never sends a form again
    return true;
  }

  // ---------------------------------------------------------------- banner (shadow DOM, no page CSS leaks)

  function banner(text, kind = "info") {
    let host = document.getElementById("rent-ext-banner");
    if (!host) {
      host = document.createElement("div");
      host.id = "rent-ext-banner";
      host.style.cssText = "position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:2147483647;";
      const root = host.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        .b{font:600 14px/1.35 system-ui,-apple-system,Segoe UI,sans-serif;display:flex;gap:10px;align-items:center;
           padding:11px 14px;border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.25);max-width:min(560px,92vw);
           background:#14213d;color:#f3eee3;border:2px solid #f3eee3}
        .b.warn{background:#7a4b00;color:#fff}.b.ok{background:#2f6f4f;color:#fff}.b.bad{background:#8e2b20;color:#fff}
        .m{width:26px;height:26px;border-radius:7px;background:#f3eee3;color:#14213d;display:grid;place-items:center;font-weight:800;flex:none}
        button{all:unset;cursor:pointer;opacity:.75;padding:0 4px;font-size:18px}button:hover{opacity:1}
      </style><div class="b"><span class="m">r</span><span class="t"></span><button title="hide">×</button></div>`;
      root.querySelector("button").addEventListener("click", () => { host.style.display = "none"; });
      (document.body || document.documentElement).appendChild(host);
    }
    host.style.display = "";
    host.shadowRoot.querySelector(".t").textContent = text;
    host.shadowRoot.querySelector(".b").className = `b ${kind}`;
  }

  // ---------------------------------------------------------------- platform adapters

  const ADAPTERS = {
    leboncoin: {
      contact: ["^envoyer un message$", "envoyer un message", "^contacter$", "^message$", "^contacter l'annonceur"],
      send: ["^envoyer$", "^envoyer le message$", "^envoyer mon message$", "^envoyer"],
      sentRx: /message (a bien ete |a ete )?envoye|votre message a (bien )?ete envoye|conversation demarree/,
      removedRx: /cette annonce (a ete desactivee|n'est plus (disponible|en ligne))|annonce (introuvable|supprimee)|page introuvable/,
    },
    pap: {
      contact: ["^envoyer un (e-?mail|message)", "^contacter (l'annonceur|le proprietaire|le particulier)", "^contacter$", "^e-?mail$", "^ecrire (a|au) "],
      send: ["^envoyer$", "^envoyer (le|mon) (message|e-?mail)", "^envoyer"],
      sentRx: /message a bien ete envoye|message envoye|a (bien )?ete transmis|votre (demande|message) a bien ete/,
      removedRx: /annonce (n'est plus disponible|a ete retiree|introuvable)|page introuvable/,
    },
    lacartedescolocs: {
      contact: ["^contacter", "^envoyer un message", "^ecrire (un message|a)", "^message$", "^postuler", "^je suis interesse"],
      send: ["^envoyer$", "^envoyer (le|mon) message", "^envoyer"],
      sentRx: /message (a bien ete |a ete )?envoye|votre message a ete|candidature envoyee/,
      removedRx: /annonce (n'est plus disponible|expiree|introuvable)|page introuvable/,
    },
    lokaviz: {
      contact: ["^contacter", "^envoyer un message", "^je suis interesse", "^je candidate", "^contacter le proprietaire"],
      send: ["^envoyer$", "^envoyer (le|mon|ma) (message|demande)", "^envoyer", "^valider$"],
      sentRx: /message (a bien ete |a ete )?envoye|votre (message|demande) a (bien )?ete (envoye|transmis)|demande envoyee/,
      removedRx: /logement (n'est plus disponible|introuvable)|page introuvable/,
    },
    crous: {
      book: ["^reserver$", "^reserver ce logement", "^je reserve", "^selectionner", "^ajouter (a|en) .*selection", "^demander ce logement"],
      confirm: ["^valider$", "^confirmer$", "^confirmer (la|ma) (demande|reservation)", "^continuer$", "^valider (la|ma) (demande|reservation)"],
      sentRx: /(demande|reservation).{0,40}(enregistr|envoy|confirm|prise en compte)/,
      paymentRx: /paiement|payer|carte bancaire|regler/,
      removedRx: /n'est plus disponible|aucun logement|logement introuvable/,
    },
  };

  function findMessageBox() {
    const boxes = [...document.querySelectorAll("textarea, [contenteditable=true][role=textbox]")].filter(visible);
    const scored = boxes.map((el) => {
      const key = norm([el.name, el.id, el.placeholder, el.getAttribute("aria-label")].join(" "));
      let s = el.getBoundingClientRect().height;
      if (/message|texte|contenu|presentation|description|motivation/.test(key)) s += 500;
      if (/search|recherche|comment/.test(key)) s -= 400;
      return [s, el];
    }).sort((a, b) => b[0] - a[0]);
    return scored.length ? scored[0][1] : null;
  }

  function fieldKey(el) {
    const label = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
    return norm([el.name, el.id, el.placeholder, el.getAttribute("aria-label"), el.autocomplete, el.type, label && label.innerText,
                 el.closest("label") && el.closest("label").innerText].filter(Boolean).join(" "));
  }

  /** Name / e-mail / phone fields of the SAME form as the message box (PAP-style contact forms). */
  function fillContactFields(box, contact) {
    if (!contact) return;
    let scope = box.closest("form");
    if (!scope) { scope = box.parentElement; for (let i = 0; i < 4 && scope && scope.querySelectorAll("input").length < 2; i++) scope = scope.parentElement; }
    if (!scope) return;
    const full = [contact.first_name, contact.last_name].filter(Boolean).join(" ");
    for (const el of scope.querySelectorAll("input")) {
      if (!visible(el) || el.value || ["hidden", "checkbox", "radio", "submit", "button", "file", "password"].includes(el.type)) continue;
      const k = fieldKey(el);
      if (/e-?mail|courriel/.test(k) && contact.email) setValue(el, contact.email);
      else if (/tel|phone|portable|mobile/.test(k) && contact.phone) setValue(el, contact.phone);
      else if (/prenom|first|given/.test(k) && contact.first_name) setValue(el, contact.first_name);
      else if (/\bnom\b|last|family/.test(k) && contact.last_name) setValue(el, contact.last_name);
      else if (/name|identite/.test(k) && full) setValue(el, full);
    }
  }

  function setMessage(box, text) {
    if (box.tagName === "TEXTAREA") return setValue(box, text);
    box.focus(); // contenteditable chat boxes
    document.execCommand("selectAll", false);
    if (text) document.execCommand("insertText", false, text);
    else document.execCommand("delete", false);
  }

  // ---------------------------------------------------------------- message length (regle.md §4, 18/11)
  //
  // A box may take only so many characters (PAP: 1 000). A browser enforces `maxlength` only while someone
  // types: text set by code goes in whole, then the site refuses it ("Ce message est trop long.") and no
  // confirmation ever comes. So the limit is looked for BEFORE Send: the box's own limit, a counter next to
  // it, reading the text back (a page that cut it has a limit), the limit the server knows. The text that
  // fits goes in (yours stays yours); none fits = nothing is sent. Line breaks count 2 (sent as CR LF).

  const weightOf = (t) => { const s = (t || "").replace(/\r\n/g, "\n"); return s.length + (s.match(/\n/g) || []).length; };
  const fmtN = (n) => Number(n).toLocaleString("en-US");
  // "0 / 1000 caractères", "1000 caractères maximum", "max. 500 characters", "500 signes max"
  const COUNTER_RX = new RegExp([
    /(?:\/|sur)\s*(\d{2,5})\s*(?:caracteres|characters|car\.|signes)/.source,
    /(\d{2,5})\s*(?:caracteres|characters|signes)\s*(?:max|maximum|autorises)/.source,
    /(?:max(?:imum)?\.?|limite de|up to|jusqu'a)\s*(\d{2,5})\s*(?:caracteres|characters|signes)/.source,
  ].join("|"));
  // what a site says when it refused a text for its length
  const TOO_LONG_RX = /trop long|too long|depasse (la limite|le nombre maximum)|exceeds? (the )?(maximum|limit)|(\d{2,5}) caracteres (maximum|max)|maximum (de )?(\d{2,5}) caracteres|limite de (\d{2,5}) caracteres/;
  const numberIn = (text) => { const m = (text || "").match(/(\d{2,5})\s*(caracteres|characters|signes)/); return m ? Number(m[1]) : null; };

  /** The limit of this box as the page shows it: {limit, source} or null. */
  function boxLimit(box) {
    const ml = Number(box.getAttribute("maxlength") || box.getAttribute("data-maxlength") || box.getAttribute("aria-valuemax") || 0);
    if (ml >= 20 && ml <= 100000) return { limit: ml, source: "page" };
    let scope = box.parentElement;
    for (let i = 0; i < 3 && scope; i++, scope = scope.parentElement) {
      const t = norm(scope.innerText || "");
      if (t.length > 1500) break; // that's the page, not the box's surroundings
      const m = t.match(COUNTER_RX);
      const n = m && Number(m[1] || m[2] || m[3]);
      if (n >= 20 && n <= 100000) return { limit: n, source: "counter" };
    }
    return null;
  }

  const boxText = (box) => (box.tagName === "TEXTAREA" || box.tagName === "INPUT" ? box.value : box.innerText) || "";
  const bare = (t) => (t || "").replace(/\s+/g, "");

  /** Choose the text that fits (rent's own rule, the same as the server's): reserved for this platform first,
   *  then the full text (or yours), then the longest other one. */
  function bestFit(options, platform, limit) {
    const fits = (o) => limit == null || o.weight <= limit;
    const reserved = options.filter((o) => (o.platforms || []).includes(platform) && fits(o));
    if (reserved.length) return reserved.reduce((a, b) => (b.weight > a.weight ? b : a));
    const main = options.find((o) => (o.version === "full" || o.version === "edited") && fits(o));
    if (main) return main;
    const others = options.filter((o) => !(o.platforms || []).length && o.version !== "full" && o.version !== "edited" && fits(o));
    return others.length ? others.reduce((a, b) => (b.weight > a.weight ? b : a)) : null;
  }

  function jobOptions(job) {
    const raw = job.options && job.options.length ? job.options : [{ version: job.version || "edited", name: "Your text", platforms: [], text: job.message }];
    return raw.map((o) => ({ ...o, weight: weightOf(o.text) }));
  }

  /**
   * Put the text that fits in the box. The text in place goes first while it fits (a version you picked is
   * kept). Returns {opt, limit} or {tooLong, limit, weight} (nothing left in the box).
   */
  async function fillFitting(box, options, platform, knownLimit) {
    const seen = boxLimit(box);
    let limit = seen || (knownLimit ? { limit: knownLimit, source: "known" } : null);
    const current = options[0];
    let opt = !limit || current.weight <= limit.limit ? current : bestFit(options, platform, limit.limit);
    for (let round = 0; round < 4; round++) {
      if (!opt) return { tooLong: true, limit, weight: Math.min(...options.map((o) => o.weight)) };
      setMessage(box, opt.text);
      await sleep(400);
      const got = boxText(box);
      // the page cut it: that's its limit (chat boxes with no limit written on them)
      if (bare(got).length + 3 < bare(opt.text).length && bare(got).length > 10) {
        limit = { limit: weightOf(got), source: "readback" };
        opt = bestFit(options.filter((o) => o.weight < opt.weight), platform, limit.limit);
        if (!opt) { setMessage(box, ""); return { tooLong: true, limit, weight: Math.min(...options.map((o) => o.weight)) }; }
        continue;
      }
      return { opt, limit };
    }
    setMessage(box, "");
    return { tooLong: true, limit, weight: Math.min(...options.map((o) => o.weight)) };
  }

  /** Visible notices saying "too long" (an error under the box, a toast), never the box itself. */
  function tooLongNotices(box) {
    return [...document.querySelectorAll("p, div, span, li, small, label, strong, [role=alert]")].filter((el) => {
      if (el.childElementCount > 3 || el.contains(box) || box.contains(el) || !visible(el)) return false;
      const t = norm(el.innerText || "");
      return t.length > 5 && t.length < 300 && TOO_LONG_RX.test(t);
    });
  }

  // ---------------------------------------------------------------- job runner

  let ctx = null;
  const setPhase = (phase, extra = {}) => ask({ type: "phase", phase, ...extra });
  const progress = (status, detail, heartbeat = false) => ask({ type: "progress", status, detail, heartbeat });
  async function result(status, detail, loggedIn, extra = {}) {
    const kind = status === "sent" || status === "dry_run_ok" ? "ok" : status === "uncertain" ? "warn" : "bad";
    banner(status === "sent" ? "Sent ✓" : status === "dry_run_ok" ? "Test run: form filled, NOT sent" : `${status}: ${detail}`, kind);
    // the conversation page the platform opened: that's where their answer will show up
    const threadUrl = status === "sent" && isThreadPage(ctx.job.platform) ? location.href : "";
    // extra: which version went in the box, the limit the page showed, reason "too_long"
    await ask({ type: "result", status, detail, loggedIn, threadUrl, extra });
  }

  /** Captcha / anti-bot page: ask the human, wait until it's gone. */
  async function passChallenges() {
    if (anubisRunning()) {
      banner("Checking your browser (Lokaviz anti-bot)…");
      await waitFor(() => !anubisRunning(), 60000, 1000);
    }
    if (!captchaPresent()) return true;
    const label = RENT_PLATFORMS[ctx.job.platform]?.label || "the site";
    // Cloudflare / DataDome "verifying…" pages usually clear by themselves in a real browser
    banner(`${label} is checking your browser…`);
    if (await waitFor(() => !captchaPresent(), 12000, 700)) { await sleep(1500); return true; }
    banner(`Captcha on ${label}: solve it here, rent continues by itself.`, "warn");
    await setPhase(ctx.phase, { waiting: true });
    await progress("captcha", `Solve the captcha in the ${label} tab`);
    const ok = await waitFor(() => !captchaPresent(), WAIT_USER_MS, 1000, () => progress("captcha", "still waiting for the captcha", true));
    if (!ok) { await result("failed", "Captcha not solved in time."); return false; }
    banner("Thanks! Continuing…");
    await setPhase(ctx.phase, { waiting: false });
    await sleep(1500);
    return true;
  }

  async function autoLogin(creds, beforeSubmit) {
    for (let step = 0; step < 4; step++) {
      await sleep(900);
      if (captchaPresent()) return "captcha";
      const inputs = [...document.querySelectorAll("input")].filter(visible);
      const pass = inputs.find((el) => el.type === "password");
      const user = inputs.find((el) => el.type !== "password" && /e-?mail|user|login|identifiant|j_username|username/.test(fieldKey(el)));
      if (!user && !pass) {
        const b = document.querySelector(".loginapp-button") || findByText(["^se connecter$", "^connexion$", "^me connecter$", "^s'identifier$", "^continuer avec (mon )?e-?mail", "^j'ai deja un compte"]);
        if (!b) return "no_form";
        b.click();
        await sleep(1800);
        continue;
      }
      if (user && !user.value) setValue(user, creds.username);
      if (pass) setValue(pass, creds.password);
      const form = (pass || user).form;
      const submit = findByText(["^se connecter$", "^connexion$", "^me connecter$", "^continuer$", "^suivant$", "^valider$", "^s'identifier$", "^log ?in$", "^sign ?in$"], "button, input[type=submit]")
        || (form && form.querySelector("[type=submit]"));
      await sleep(300);
      if (pass && beforeSubmit) await beforeSubmit(); // counts as THE attempt: a wrong password is never retried
      if (submit) submit.click(); else if (form && form.requestSubmit) form.requestSubmit();
      if (pass) return "submitted";
      await sleep(2000); // e-mail first, password on the next step
    }
    return "submitted";
  }

  /** Not logged in: use saved credentials once, otherwise ask you and wait. Returns true when logged in. */
  async function handleLogin() {
    const label = RENT_PLATFORMS[ctx.job.platform]?.label || ctx.job.platform;
    if (ctx.hasCreds && !ctx.loginTried) {
      await setPhase("logging_in");
      banner(`Logging you in to ${label} with the login saved in the extension…`);
      if (!onLoginPage()) { location.href = RENT_PLATFORMS[ctx.job.platform].loginUrl; return false; }
      const { creds } = await ask({ type: "credentials", platform: ctx.job.platform });
      if (creds) {
        const r = await autoLogin(creds, async () => { ctx.loginTried = true; await setPhase("logging_in", { loginTried: true }); });
        if (r === "submitted") { await sleep(4000); if (!onLoginPage()) return true; }
      }
    }
    await setPhase("waiting_login", { waiting: true });
    banner(`Log in to ${label} in this tab: rent sends your application right after.`, "warn");
    await progress("needs_login", `Log in to ${label} in the open tab`);
    const ok = await waitFor(() => !onLoginPage() && !captchaPresent() && genericLoginState() !== "logged_out", WAIT_USER_MS, 1500,
      () => progress("needs_login", "still waiting for you to log in", true));
    if (!ok) { await result("failed", `Not logged in to ${label} (timed out).`); return false; }
    return true;
  }

  async function backToListing() {
    await setPhase("open", { waiting: false });
    await progress("working", "logged in: opening the listing again");
    location.href = ctx.job.listing.url;
  }

  function confirmSent(adapter, before, box, text) {
    const after = bodyText();
    if (adapter.sentRx.test(after) && !adapter.sentRx.test(before)) return true;
    const snippet = norm(text || ctx.job.message).slice(0, 60);
    const boxGone = !box.isConnected || !visible(box) || (box.value !== undefined && box.value === "");
    return boxGone && snippet.length > 20 && after.includes(snippet) && !before.includes(snippet);
  }

  /** What the result tells rent about the text: which version went in, and the limit the page showed. */
  function textReport(opt, limit, extra = {}) {
    const out = { ...extra };
    if (opt) { out.version = opt.version; if (opt.text !== ctx.job.message) out.text = opt.text; }
    if (limit && limit.source !== "known" && limit.limit !== ctx.job.limit) { out.limit = limit.limit; out.limit_source = limit.source; }
    return out;
  }

  async function runMessageJob(adapter) {
    let box = findMessageBox();
    if (!box) {
      if (ctx.phase !== "contact_clicked") {
        if (CONTACTED_RX.test(bodyText())) return alreadyContacted("The listing page says you already contacted them.");
        const btn = await waitFor(() => findByText(adapter.contact), 9000);
        if (!btn) {
          if (onLoginPage() || genericLoginState() === "logged_out") return (await handleLogin()) && backToListing();
          return result("failed", "No contact button found (listing removed, or the page changed).");
        }
        ctx.phase = "contact_clicked";
        await setPhase("contact_clicked");
        await progress("working", "page open: clicking the contact button");
        btn.click();
        await sleep(1800);
      }
      if (!(await passChallenges())) return;
      if (onLoginPage()) return (await handleLogin()) && backToListing();
      box = await waitFor(findMessageBox, 10000);
    }
    if (!box) return result("failed", "Message box not found (contact may need a premium account, or the page changed).");
    // the form is right there (PAP), and the page says you already wrote to them ("Propriétaire contacté le…")
    if (CONTACTED_RX.test(bodyText())) return alreadyContacted("The listing page says you already contacted them.");
    // the contact button opened an EXISTING conversation (you wrote to them yourself, outside rent)
    if (isThreadPage(ctx.job.platform)) {
      await sleep(1200);
      const { messages } = scrapeThread([ctx.job.listing.title], ctx.job.platform);
      if (messages.some((m) => m.direction === "out")) return alreadyContacted("A conversation with them already exists on the platform.");
    }

    fillContactFields(box, ctx.job.contact);
    const label = RENT_PLATFORMS[ctx.job.platform]?.label || ctx.job.platform;
    const options = jobOptions(ctx.job);
    const fill = await fillFitting(box, options, ctx.job.platform, ctx.job.limit);
    if (fill.tooLong) {
      const why = `Too long for ${label} (${fmtN(fill.weight)} / ${fmtN(fill.limit.limit)} characters) and no shorter version fits: `
        + "add one to your template in rent. Nothing was sent.";
      return result("failed", why, true, textReport(null, fill.limit, { reason: "too_long" }));
    }
    let opt = fill.opt;
    let limit = fill.limit;
    const which = () => (opt.version === "full" || opt.version === "edited" ? "" : ` (your “${opt.name}” version, ${fmtN(opt.weight)} characters)`);
    ctx.phase = "filled";
    await setPhase("filled", { chosen: { version: opt.version, text: opt.text } });
    if (ctx.job.dry_run) {
      await progress("working", "message filled (test run: not sending)");
      const lim = limit ? ` The box takes ${fmtN(limit.limit)} characters.` : "";
      return result("dry_run_ok", `Test run OK: the contact form was found and filled${which()}, nothing was sent.${lim}`, true, textReport(null, limit));
    }
    await progress("working", `message filled${which()}, looking for the Send button`);

    // a site that refuses the text as too long ("Ce message est trop long.") took nothing: the next shorter
    // version goes in, on the same page. Any other outcome stays "uncertain" (never sent twice).
    for (let round = 0; round < 6; round++) {
      const sendBtn = await waitFor(() => findByText(adapter.send, "button, input[type=submit], [role=button]"), 6000);
      if (!sendBtn) return result("failed", "Send button not found.", undefined, textReport(null, limit));
      const before = bodyText();
      const noticesBefore = new Set(tooLongNotices(box));
      if (ctx.settings && ctx.settings.confirm_before_send) {
        banner(round ? `${label} said it was too long: rent put a shorter version. Check it, then click Send yourself.`
          : "Message ready: check it, then click Send yourself.", "warn");
        await setPhase("filled", { waiting: true });
        await progress("needs_click", "waiting for you to click Send");
        const clicked = await new Promise((resolve) => {
          const t = setTimeout(() => resolve(false), WAIT_USER_MS);
          const on = (e) => { if (sendBtn.contains(e.target)) { clearTimeout(t); document.removeEventListener("click", on, true); resolve(true); } };
          document.addEventListener("click", on, true);
          const form = sendBtn.form || box.closest("form");
          if (form) form.addEventListener("submit", () => { clearTimeout(t); resolve(true); }, { once: true });
        });
        if (!clicked) return result("failed", "You didn't click Send (timed out). Nothing was sent.", undefined, textReport(null, limit));
      } else {
        await sleep(700 + Math.random() * 900);
        sendBtn.click();
      }
      ctx.phase = "send_clicked";
      await setPhase("send_clicked", { waiting: false, chosen: { version: opt.version, text: opt.text } });
      await progress("working", "Send clicked: checking that the message went through");
      await sleep(2500);
      if (!(await passChallenges())) return;
      let notice = null;
      const outcome = await waitFor(() => {
        if (confirmSent(adapter, before, box, opt.text)) return "sent";
        notice = tooLongNotices(box).find((el) => !noticesBefore.has(el));
        return notice ? "refused" : null;
      }, 9000, 500);
      if (outcome === "sent") return result("sent", `Message sent${which()}.`, true, textReport(opt, limit));
      if (outcome === "refused") {
        const said = numberIn(norm(notice.innerText));
        limit = { limit: said && said < opt.weight ? said : opt.weight - 1, source: "refusal" };
        const next = bestFit(options.filter((o) => o.weight < opt.weight), ctx.job.platform, limit.limit);
        xlog("too_long_refused", { weight: opt.weight, said: said || null, next: next ? next.weight : null });
        if (!next) {
          ctx.phase = "filled";
          await setPhase("filled", { chosen: null });
          return result("failed", `${label} refused the message as too long (${fmtN(opt.weight)} characters) and no shorter version fits: `
            + "add one to your template in rent. Nothing was sent.", true, textReport(null, limit, { reason: "too_long", version: opt.version }));
        }
        // the site said no: nothing left, so this is a new first try with the shorter text
        ctx.phase = "filled";
        opt = next;
        await setPhase("filled", { chosen: { version: opt.version, text: opt.text } });
        await progress("working", `${label} said the message was too long: trying your “${opt.name}” version (${fmtN(opt.weight)} characters)`);
        banner(`${label} said the message was too long: rent is sending your “${opt.name}” version.`, "warn");
        setMessage(box, opt.text);
        await sleep(800);
        continue;
      }
      if (onLoginPage()) return result("failed", "The platform asked to log in when sending.", undefined, textReport(null, limit));
      return result("uncertain", `Clicked Send but couldn't confirm it: check your messages on ${label}.`, true, textReport(opt, limit));
    }
    return result("uncertain", `Clicked Send several times without a confirmation: check your messages on ${label}.`, true, textReport(opt, limit));
  }

  async function runCrousJob(A) {
    if (ctx.phase === "open") {
      const btn = await waitFor(() => findByText(A.book), 9000);
      if (!btn) {
        if (onLoginPage() || genericLoginState() === "logged_out") return (await handleLogin()) && backToListing();
        return result("failed", A.removedRx.test(bodyText()) ? "The room is no longer available." : "No 'Réserver' button found (room taken or the flow changed).");
      }
      if (ctx.job.dry_run) return result("dry_run_ok", "The 'Réserver' button is there (dry run, nothing clicked).", true);
      ctx.phase = "crous_booked";
      await setPhase("crous_booked");
      await progress("working", "booking clicked");
      btn.click();
      await sleep(2500);
    }
    if (!(await passChallenges())) return;
    if (onLoginPage()) return (await handleLogin()) && backToListing();
    if (ctx.phase === "crous_booked") {
      const confirm = await waitFor(() => findByText(A.confirm), 6000);
      if (confirm) {
        ctx.phase = "crous_confirmed";
        await setPhase("crous_confirmed");
        confirm.click();
        await sleep(3000);
      }
    }
    const text = bodyText();
    if (A.paymentRx.test(text)) {
      banner("Payment step reached: pay now in this tab to secure the room.", "warn");
      await ask({ type: "progress", status: "needs_click", detail: "payment step" });
      return result("uncertain", "Reached the PAYMENT step: finish it in the open tab to secure the room.", true);
    }
    if (A.sentRx.test(text)) return result("sent", "Booking request registered.", true);
    return result("uncertain", "Clicked through the booking; couldn't confirm the result. Check the open tab.", true);
  }

  async function runJob() {
    const A = ADAPTERS[ctx.job.platform];
    if (!A) return result("failed", `No browser support for ${ctx.job.platform} yet.`);
    banner(ctx.job.dry_run ? "rent: test run (nothing will be sent)…" : "rent is sending your application…");
    if (ctx.phase === "open") progress("working", "listing opened in your browser");
    await sleep(1500);
    if (!(await passChallenges())) return;

    if (ctx.phase === "send_clicked") { // the page reloaded after Send
      const ok = A.sentRx && A.sentRx.test(bodyText());
      return result(ok ? "sent" : "uncertain", ok ? "Message sent." : "Page reloaded after Send: check your messages on the platform.", true);
    }
    if (ctx.phase === "logging_in" || ctx.phase === "waiting_login") {
      if (onLoginPage()) { if (!(await handleLogin())) return; }
      return backToListing();
    }
    if (onLoginPage()) {
      if (!(await handleLogin())) return;
      return backToListing();
    }
    if (A.removedRx && A.removedRx.test(bodyText()) && !findMessageBox()) return result("failed", "The listing is no longer online.");
    if (ctx.phase === "filled") ctx.phase = "contact_clicked"; // reloaded before Send: fill again
    return ctx.job.platform === "crous" ? runCrousJob(A) : runMessageJob(A);
  }

  // ---------------------------------------------------------------- conversations (threads)
  //
  // Generic reading of a chat page, whatever its CSS: the messages are in the scrolling area above
  // the reply box; a bubble on the right is yours, on the left theirs. Timestamps and the listing
  // card are dropped. If a platform reads badly, an outline of the page layout (tags and sizes,
  // never any text) is sent to your rent server once, to fix the selectors.

  const THREAD_RX = {
    leboncoin: /^\/messages?\/./i,
    lacartedescolocs: /\/(messages?|messagerie|conversations?|discussions?|inbox)(\/|$)./i,
  };
  // How each platform marks its chat (learned from the layout outlines of the real pages).
  // Everything that isn't a marked message (seller cards, notices, the inbox list) is ignored.
  const CHAT_DOM = {
    leboncoin: {
      bubble: '[data-qa-id="message-bubble"]', send: '[data-qa-id="message-send"]',
      // inbox items link to /messages/id/<uuid>; the listing is identified by the ad link shown in the conversation
      inboxItem: '[data-qa-id^="list-item"]', inboxScroll: 'ul[role=list]',
    },
    lacartedescolocs: {
      bubble: "li.chatmessagecontent", text: ".chatboxmessagecontent > p",
      side: (el) => (el.classList.contains("self") ? "out" : "in"),
      send: ".chat_input_submit_btn", listingTitle: ".chat_listing_title", listingPrice: ".thumb_rent",
      inboxItem: ".conversation_list > li", inboxSig: ".chat_name, .chat_resume", inboxScroll: ".conversations_list_container",
      inboxActive: ".conversation_list > li.active_chat_cell",
    },
  };
  // notices the PLATFORM writes in the thread: never an answer from the landlord
  const SYSTEM_RX = /message automatique|reponse automatique|vous avez partage votre profil|profil locataire|vous pouvez modifier ou gerer|a propos de ce vendeur|a propos de l.annonceur|membre depuis|conseils? de securite|pour votre securite|ne (communiquez|payez|envoyez) jamais|cette annonce (a ete|n.est plus)|annonce (supprimee|desactivee|expiree)|a consulte votre|vous a envoye une demande|est en ligne|derniere connexion|repond (generalement|en moyenne)|signaler (ce|cet|la)|bloquer (ce|cet)/;
  const AD_LINK_RX = { leboncoin: /\/(ad\/[a-z_]+\/\d+|[a-z_]+\/\d{8,}(\.htm)?)/i, lacartedescolocs: /\/a\/[a-z0-9]+/i };
  // PAP: "Propriétaire contacté le 12/11/2026" under the contact form (shown when it remembers you wrote)
  const CONTACTED_RX = /vous avez (deja )?(contacte|ecrit|envoye un message)|voir (la|ma|votre) conversation|conversation en cours|deja (contacte|echange)|vous avez deja echange|reprendre la conversation|proprietaire contacte le/;
  // a line that is ONLY a date / time / read receipt (never "Samedi 14h, ça vous va ?")
  // (built from regex literals: a "\d" inside a plain string would silently become "d")
  const MONTH = /(janv|fevr|mars|avr|mai|juin|juil|aout|sept|oct|nov|dec)\w*\.?/.source;
  const CLOCK = /\d{1,2}[:h]\d{2}/.source;
  const DAY = /(lun|mar|mer|jeu|ven|sam|dim)\w*\.?/.source;
  const NUMDATE = /\d{1,2}\/\d{1,2}(\/\d{2,4})?/.source;
  const DD = /\d{1,2}/.source;
  const YYYY = /\d{4}/.source;
  const TIME_LINE = new RegExp(`^(${[
    `${CLOCK}( ?(am|pm))?`,
    `(aujourd ?hui|hier)( a)?( ${CLOCK})?`,
    "lu|vu|envoye|delivre|ouvert|non lu",
    `${NUMDATE}( a)?( ${CLOCK})?`,
    `${DAY} (${DD}( ${MONTH})?( ${YYYY})?( a)?( ${CLOCK})?|${CLOCK})`,
    `${DD} ${MONTH}( ${YYYY})?( a)?( ${CLOCK})?`,
  ].join("|")})$`, "i");
  // semantic hints only (data-* attributes, BEM classes): utility classes like "text-left" mean nothing here
  const OUT_HINT = /(^|[-_ ])(mine|own|self|sent|outgoing|is-?mine|from-?me|by-?me|author-?me)([-_ ]|$)/i;
  const IN_HINT = /(^|[-_ ])(received|incoming|from-?them|other-?user|interlocutor|recipient)([-_ ]|$)/i;
  const PRICE_ONLY = /^[\d\s.,]+ ?(€|eur)( ?\/ ?mois| cc| hc)?$/i;

  const isThreadPage = (platform) => !!(THREAD_RX[platform] && THREAD_RX[platform].test(location.pathname));

  function messageArea(box) {
    if (!box) return null;
    const br = box.getBoundingClientRect();
    // 1. a scroll container above the reply box (even if the thread is still too short to scroll)
    let best = null;
    let bestArea = 0;
    for (const el of document.querySelectorAll("div, section, ul, ol, main, article")) {
      if (el.contains(box) || !visible(el)) continue;
      if (!/(auto|scroll)/.test(getComputedStyle(el).overflowY)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 200 || r.height < 80) continue;
      if (r.top >= br.top || r.right <= br.left || r.left >= br.right) continue; // above the box, same column
      if (r.width * r.height > bestArea) { best = el; bestArea = r.width * r.height; }
    }
    if (best) return best;
    // 2. walking up from the reply box: the tallest block right above it
    for (let node = box.closest("form") || box.parentElement, i = 0; node && i < 8; node = node.parentElement, i++) {
      let pick = null;
      let h = 0;
      for (let sib = node.previousElementSibling; sib; sib = sib.previousElementSibling) {
        const r = sib.getBoundingClientRect();
        if (r.height > h && r.height >= 80 && r.width >= 200) { pick = sib; h = r.height; }
      }
      if (pick) return pick;
    }
    return null;
  }

  /** The thread pane: the smallest element holding both the messages and the reply box (not the inbox list next to it). */
  function threadPane(area, box) {
    if (!area || !box) return area || document.body;
    let p = area;
    while (p && !p.contains(box)) p = p.parentElement;
    return p || document.body;
  }

  function semantic(el) {
    if (!el) return "";
    const classes = (el.getAttribute("class") || "").split(/\s+/)
      .filter((c) => !/^(text|justify|items|self|float|m[lrxy]?|p[lrxy]?|left|right|flex|grid|w|h|max|min|bg|border|rounded|gap|space)-/.test(c));
    return `${classes.join(" ")} ${el.getAttribute("data-qa-id") || ""} ${el.getAttribute("data-testid") || ""}`;
  }

  /** Left or right of the conversation? (null = centered / full width: a notice, not a message) */
  function sideOf(b, ar) {
    for (let p = b.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) { // the row the bubble sits in
      const c = p.getAttribute("class") || "";
      if (/(^|\s)justify-(end|flex-end)(\s|$)/.test(c) || getComputedStyle(p).justifyContent === "flex-end") return "out";
      if (/(^|\s)justify-(start|flex-start)(\s|$)/.test(c)) return "in";
    }
    const hint = [b, b.parentElement, b.parentElement && b.parentElement.parentElement].map(semantic).join(" ");
    if (OUT_HINT.test(hint)) return "out";
    if (IN_HINT.test(hint)) return "in";
    const r = b.getBoundingClientRect();
    const leftGap = r.left - ar.left;
    const rightGap = ar.right - r.right;
    if (r.width > ar.width * 0.8 || Math.abs(leftGap - rightGap) < 24) return null;
    return rightGap < leftGap ? "out" : "in";
  }

  function bubbleText(b) {
    return (b.innerText || "").split("\n").map((x) => x.trim())
      .filter((x) => x && !TIME_LINE.test(timeish(x)) && !PRICE_ONLY.test(norm(x))).join("\n").trim();
  }

  function timeish(line) {
    return norm(line).replace(/[,·•|]/g, " ").replace(/\s+/g, " ").trim();
  }

  function scrapeThread(skipTitles = [], platform = null) {
    const box = findMessageBox();
    const area = messageArea(box) || document.querySelector("main") || document.body;
    const ar = area.getBoundingClientRect();
    const skip = skipTitles.map(norm).filter((t) => t.length >= 6);
    const keep = (body) => body && !skip.includes(norm(body)) && !SYSTEM_RX.test(norm(body));
    const out = [];
    const dom = CHAT_DOM[platform || rentPlatformOf(location.hostname)] || {};
    const scope = dom.bubble && area.querySelector(dom.bubble) ? area : document;
    const marked = dom.bubble ? [...scope.querySelectorAll(dom.bubble)].filter(visible) : [];
    if (marked.length) { // the platform tells us which elements are messages
      for (const b of marked) {
        const body = bubbleText((dom.text && b.querySelector(dom.text)) || b);
        const direction = dom.side ? dom.side(b) : sideOf(b, ar);
        const row = b.closest("li") || b.parentElement;
        if (direction && keep(body) && !SYSTEM_RX.test(norm(row ? row.innerText : ""))) out.push({ direction, body });
      }
      return { messages: out, pane: threadPane(area, box) };
    }
    // any other chat page: text blocks grouped into bubbles, side from their position
    const form = box ? (box.closest("form") || box.parentElement) : null;
    const leaves = [];
    for (const el of area.querySelectorAll("p, span, div, li")) {
      if (!visible(el) || (form && form.contains(el))) continue;
      if (el.closest("button, a, header, nav, footer, time, [role=button], [aria-hidden=true]")) continue;
      if ([...el.children].some((c) => /block|flex|grid|list-item|table/.test(getComputedStyle(c).display))) continue;
      if (leaves.some((l) => l.contains(el))) continue;
      const t = norm(el.innerText || "");
      if (!t || TIME_LINE.test(timeish(t)) || PRICE_ONLY.test(t) || skip.includes(t)) continue;
      leaves.push(el);
    }
    const bubbleOf = (el) => {
      let b = el;
      for (let q = el.parentElement; q && q !== area; q = q.parentElement) {
        if (q.getBoundingClientRect().width > ar.width * 0.85) break;
        b = q;
      }
      return b;
    };
    const bubbles = [];
    for (const leaf of leaves) {
      const b = bubbleOf(leaf);
      if (!bubbles.includes(b) && !bubbles.some((x) => x.contains(b))) bubbles.push(b);
    }
    for (const b of bubbles) {
      const direction = sideOf(b, ar);
      const body = bubbleText(b);
      if (direction && keep(body)) out.push({ direction, body });
    }
    return { messages: out, pane: threadPane(area, box) };
  }

  /** The listing this thread is about: its links and titles, outside the list of your other conversations. */
  function threadInfo(platform) {
    const rx = AD_LINK_RX[platform];
    const dom = CHAT_DOM[platform] || {};
    const inList = (el) => !!el.closest('[data-qa-id^="list-item"], [role=list] [role=listitem] a[href*="/messages"], .conversation_list, nav, header, footer');
    const anchors = [...document.querySelectorAll("a[href]")].filter((a) => visible(a) && !inList(a));
    const ad_urls = anchors.map((a) => a.href).filter((h) => rx && rx.test(h)).slice(0, 10);
    const listingEl = dom.listingTitle ? document.querySelector(dom.listingTitle) : null;
    const priceEl = dom.listingPrice ? document.querySelector(dom.listingPrice) : null;
    const listing_title = listingEl ? `${(listingEl.innerText || "").trim()} ${priceEl ? (priceEl.innerText || "").trim() : ""}`.trim() : "";
    const titles = [...(listing_title ? [listing_title] : []),
      ...[...document.querySelectorAll("h1, h2, h3, h4, p, a[href]")].filter((e) => visible(e) && !inList(e))
        .map((e) => (e.innerText || "").trim()).filter((t) => t.length >= 6 && t.length < 160)].slice(0, 40);
    return { ad_urls, titles, listing_title };
  }

  /** A listing title matches a text even when the platform shortened it ("Studio meublé proche…"). */
  function titleMatches(title, text) {
    const t = norm(title);
    const x = norm(text);
    if (t.length < 10 || !x) return false;
    if (x.includes(t) || x.includes(t.slice(0, 24))) return true;
    const words = t.split(" ").filter((w) => w.length >= 4);
    const hits = words.filter((w) => x.includes(w)).length;
    return words.length >= 3 && hits / words.length >= 0.75;
  }

  /** Is this thread about one of the listings you applied to? (Nothing else is ever reported.) */
  function aboutApplied(applied, info) {
    return (applied || []).some((a) => (a.source_id && info.ad_urls.some((u) => u.includes(a.source_id)))
      || info.titles.some((t) => titleMatches(a.title, t)));
  }

  function outline(root, maxNodes = 2500) {
    const lines = [];
    let n = 0;
    const walk = (el, depth) => {
      if (n++ > maxNodes || depth > 32) return;
      const r = el.getBoundingClientRect();
      if (!r.width && !r.height) return;
      const c = (el.getAttribute("class") || "").split(/\s+/).filter(Boolean).slice(0, 4).map((x) => x.slice(0, 40)).join(".");
      const attrs = ["data-qa-id", "data-testid", "role"].map((a) => (el.getAttribute(a) ? `[${a}=${el.getAttribute(a).slice(0, 40)}]` : "")).join("");
      const own = [...el.childNodes].filter((x) => x.nodeType === 3).map((x) => x.textContent.trim()).join("").length;
      const st = getComputedStyle(el);
      lines.push(`${"  ".repeat(depth)}${el.tagName.toLowerCase()}${c ? `.${c}` : ""}${attrs} x=${Math.round(r.left)} w=${Math.round(r.width)} y=${Math.round(r.top)} h=${Math.round(r.height)} ${st.display}${/(auto|scroll)/.test(st.overflowY) ? " scroll" : ""}${own ? ` text=${own}` : ""}`);
      for (const child of el.children) walk(child, depth + 1);
    };
    walk(root, 0);
    return lines.join("\n");
  }

  function sendDebugOutline(platform, page, empty) {
    ask({ type: "debug_dom", platform, page, empty, path: location.pathname.replace(/[0-9a-f-]{6,}|\d{4,}/gi, ":id"), outline: outline(document.body) });
  }

  async function reportThread(platform, extra = {}) {
    const { messages } = scrapeThread(extra.skipTitles || [], platform);
    const info = threadInfo(platform);
    sendDebugOutline(platform, "thread", !messages.length);
    if (!messages.length) return { ok: false, messages };
    const r = await ask({ type: "thread", report: { platform, url: location.href, conversation_id: extra.conversation_id || null,
                                                    ad_urls: info.ad_urls, titles: info.titles, listing_title: info.listing_title, messages } });
    return { ok: true, messages, matched: r && r.matched };
  }

  function sendButtonNear(box) {
    let scope = box.closest("form") || box.parentElement;
    for (let i = 0; i < 4 && scope && !scope.querySelector("button, [role=button], input[type=submit]"); i++) scope = scope.parentElement;
    const buttons = scope ? [...scope.querySelectorAll("button, [role=button], input[type=submit]")].filter((b) => visible(b) && !b.disabled) : [];
    return buttons.find((b) => /envoyer|send/i.test(labelOf(b))) || buttons[buttons.length - 1] || null;
  }

  async function replyResult(task, status, detail, extra = {}) {
    banner(status === "sent" ? "Reply sent ✓" : status === "uncertain" ? "Reply: couldn't confirm it was sent" : `Reply not sent: ${detail}`,
      status === "sent" ? "ok" : status === "uncertain" ? "warn" : "bad");
    await ask({ type: "reply_result", id: task.id, status, detail, extra });
  }

  const limitReport = (limit, task, extra = {}) =>
    (limit && limit.source !== "known" && limit.limit !== task.limit ? { ...extra, limit: limit.limit, limit_source: limit.source } : extra);

  async function runReply(task) {
    banner("rent is sending your reply…");
    await sleep(2500);
    if (anubisRunning()) await waitFor(() => !anubisRunning(), 60000, 1000);
    if (captchaPresent()) {
      banner("Captcha: solve it here, rent sends your reply right after.", "warn");
      await ask({ type: "task_waiting" });
      if (!(await waitFor(() => !captchaPresent(), WAIT_USER_MS, 1000))) return replyResult(task, "failed", "Captcha not solved in time.");
      await sleep(1500);
    }
    if (onLoginPage()) return replyResult(task, "failed", "You're logged out of the platform: log in, then send it again.");
    const box = await waitFor(findMessageBox, 12000);
    if (!box) return replyResult(task, "failed", "Reply box not found on the conversation page.");
    // the same length check as an application: never sent cut, never refused
    const label = RENT_PLATFORMS[task.platform]?.label || task.platform;
    const tooLong = (w, limit) => replyResult(task, "failed", `Too long for ${label} (${fmtN(w)} / ${fmtN(limit.limit)} characters): `
      + "shorten it and send it again. Nothing was sent.", limitReport(limit, task, { reason: "too_long" }));
    const w = weightOf(task.body);
    const fill = await fillFitting(box, [{ version: "edited", name: "Your reply", platforms: [], text: task.body, weight: w }],
      task.platform, task.limit);
    if (fill.tooLong) return tooLong(w, fill.limit);
    const before = bodyText();
    await sleep(600 + Math.random() * 800);
    const A = ADAPTERS[task.platform] || {};
    const dom = CHAT_DOM[task.platform] || {};
    const sendBtn = (dom.send && [...document.querySelectorAll(dom.send)].find(visible))
      || findByText([...(A.send || ["^envoyer"]), "^send$"], "button, input[type=submit], [role=button]") || sendButtonNear(box);
    if (!sendBtn) return replyResult(task, "failed", "Send button not found.", limitReport(fill.limit, task));
    const noticesBefore = new Set(tooLongNotices(box));
    sendBtn.click();
    await sleep(2500);
    const snippet = norm(task.body).slice(0, 50);
    let notice = null;
    const outcome = await waitFor(() => {
      const empty = !box.isConnected || (box.value !== undefined ? box.value === "" : !(box.innerText || "").trim());
      if (empty && bodyText().includes(snippet) && !before.includes(snippet)) return "sent";
      notice = tooLongNotices(box).find((el) => !noticesBefore.has(el));
      return notice ? "refused" : null;
    }, 9000, 500);
    if (outcome === "refused") { // the site said no: nothing left
      const said = numberIn(norm(notice.innerText));
      return tooLong(w, { limit: said && said < w ? said : w - 1, source: "refusal" });
    }
    await reportThread(task.platform, { conversation_id: task.conversation_id });
    return replyResult(task, outcome === "sent" ? "sent" : "uncertain", outcome === "sent" ? "" : "Clicked Send but couldn't confirm it: check the conversation.",
      limitReport(fill.limit, task));
  }

  /** Conversation pages load their messages after the page itself: wait until they're there and stop changing. */
  async function waitThreadLoaded(platform, maxMs = 15000) {
    const dom = CHAT_DOM[platform] || {};
    const count = () => (dom.bubble
      ? [...document.querySelectorAll(dom.bubble)].filter((b) => visible(b) && bubbleText(b).length > 1).length
      : scrapeThread([], platform).messages.length);
    let last = -1;
    let since = Date.now();
    const end = Date.now() + maxMs;
    while (Date.now() < end) {
      const n = count();
      if (n !== last) { last = n; since = Date.now(); } else if (n > 0 && Date.now() - since > 1500) return n;
      await sleep(400);
    }
    return Math.max(last, 0);
  }

  async function runSync(task) {
    await sleep(2000);
    if (anubisRunning()) await waitFor(() => !anubisRunning(), 30000, 1000);
    if (captchaPresent() || onLoginPage()) {
      if (onLoginPage()) ask({ type: "login_state", platform: task.platform, status: "logged_out" });
      return ask({ type: "task_done" });
    }
    await waitFor(findMessageBox, 10000);
    await waitThreadLoaded(task.platform);
    const r = await reportThread(task.platform, { conversation_id: task.conversation_id });
    if (!r.ok) ask({ type: "task_done", conversation_id: task.conversation_id, failed: true });
  }

  async function runInbox(task, applied) {
    await sleep(3000);
    if (captchaPresent() || onLoginPage()) {
      xlog("inbox_blocked", { captcha: captchaPresent(), login: onLoginPage() });
      return ask({ type: "task_done" });
    }
    const rx = THREAD_RX[task.platform];
    const mine = (applied || []).filter((a) => a.platform === task.platform);
    const threadLinks = () => [...document.querySelectorAll("a[href]")].filter((a) => {
      try { return rx && rx.test(new URL(a.href).pathname); } catch (_) { return false; }
    });
    if (!threadLinks().length && location.pathname === "/") {
      // we only know the site: follow its own "Messages" link (once, from the home page)
      const link = findByText(["^messages?$", "^messagerie$", "^mes messages$", "^conversations?$", "^ma messagerie$"], "a[href]");
      if (link) { location.href = link.href; return; }
    }
    const dom = CHAT_DOM[task.platform] || {};
    if (dom.inboxItem) {
      if (!(await waitFor(() => document.querySelector(dom.inboxItem), 12000))) {
        xlog("inbox_no_list", { title: document.title.slice(0, 60) });
        sendDebugOutline(task.platform, "inbox", true);
        return ask({ type: "thread_links", platform: task.platform, links: [] });
      }
      const found = await clickThroughInbox(task.platform, dom, mine);
      if (found === null) return; // moved to the next conversation: the scan goes on after the page loads
      return ask({ type: "thread_links", platform: task.platform, links: found });
    }
    await waitFor(() => threadLinks().length, 6000);
    const links = [];
    for (const a of threadLinks()) {
      const text = ((a.closest("li, [role=listitem], article") || a).innerText || "").replace(/\s+/g, " ").trim().slice(0, 300);
      if (mine.some((x) => titleMatches(x.title, text))) links.push({ href: a.href, text });
    }
    sendDebugOutline(task.platform, "inbox", !links.length);
    await ask({ type: "thread_links", platform: task.platform, links: links.slice(0, 50) });
  }

  /** For inboxes without listing titles: open each conversation once, read its listing, remember it. */
  /** Scroll the conversation list to its end so older conversations load too. */
  async function loadWholeInbox(dom) {
    const box = dom.inboxScroll && document.querySelector(dom.inboxScroll);
    if (!box) return;
    let count = -1;
    for (let i = 0; i < 15 && document.querySelectorAll(dom.inboxItem).length !== count; i++) {
      count = document.querySelectorAll(dom.inboxItem).length;
      box.scrollTop = box.scrollHeight;
      await sleep(900);
    }
    box.scrollTop = 0;
  }

  /** Which listing a conversation is about: the ad link shown with it (exact), else its title. */
  function conversationListing(platform, dom) {
    const info = threadInfo(platform);
    const title = dom.listingTitle ? ((document.querySelector(dom.listingTitle) || {}).innerText || "").trim() : (info.titles[0] || "");
    const price = dom.listingPrice ? ((document.querySelector(dom.listingPrice) || {}).innerText || "").trim() : "";
    return { ad: info.ad_urls[0] || "", title, price };
  }

  /** Surface, rooms and rent read in any language ("3 rooms · 63 m²", "3 pièces de 63 m²", "750€"). */
  function factsOf(text) {
    const t = norm(text);
    const m2 = t.match(/(\d+(?:[.,]\d+)?)\s*m(?:²|2)(?![a-z0-9])/);
    const rooms = t.match(/(\d+)\s*(?:rooms?|pieces?|chambres?|bedrooms?)(?![a-z])/);
    const price = t.match(/(\d[\d\s.]*)\s*(?:€|eur)/);
    const num = (x) => (x ? parseFloat(x.replace(/\s/g, "").replace(",", ".")) : null);
    return {
      surface: m2 ? num(m2[1]) : null,
      rooms: rooms ? parseInt(rooms[1], 10) : /\bstudio\b/.test(t) ? 1 : null,
      price: price ? num(price[1].replace(/\./g, "")) : null,
    };
  }

  /** The conversation's listing is this application's: same link, same title, or same numbers. */
  function sameListing(a, e) {
    if (a.source_id && e.ad && e.ad.includes(a.source_id)) return 3;
    if (titleMatches(a.title, e.title)) return 2;
    const f = factsOf(`${e.title} ${e.price || ""}`);
    if (!f.surface || !a.surface || Math.abs(f.surface - a.surface) > 1.5) return 0;
    if (f.rooms && a.rooms && f.rooms !== a.rooms) return 0;
    if (f.price && a.price) return Math.abs(f.price - a.price) / a.price <= 0.05 ? 2 : 0;
    return 1; // surface (and rooms) only: used when nothing better matches
  }

  /** The application a conversation belongs to (the best and only best match), or null. */
  function bestApplication(mine, e) {
    const scored = mine.map((a) => [sameListing(a, e), a]).filter(([sc]) => sc > 0).sort((x, y) => y[0] - x[0]);
    if (!scored.length) return null;
    if (scored.length > 1 && scored[0][0] === scored[1][0] && scored[0][1].source_id !== scored[1][1].source_id) {
      // two of your listings fit equally: keep it only if they're the same flat posted twice (same title and rent)
      const [a, b] = [scored[0][1], scored[1][1]];
      if (!(norm(a.title) === norm(b.title) && a.price === b.price)) return null;
    }
    return scored[0][1];
  }

  function inboxSig(item, dom) {
    if (!item) return "";
    if (dom.inboxSig) return norm([...item.querySelectorAll(dom.inboxSig)].map((e) => e.innerText || "").join(" ")).slice(0, 120);
    const a = item.querySelector("a[href]");
    return a ? new URL(a.getAttribute("href"), location.href).pathname : "";
  }

  const isUnread = (item) => [...item.querySelectorAll("[role=status]")].some((b) => /\d/.test(b.innerText || ""));

  /** Open each conversation of the inbox ONCE to learn which listing it's about. Every finding is saved and sent
   *  right away, so an interrupted scan (or a site that reloads the page on each click) just continues next time. */
  // a short activity log sent to YOUR rent server (no message text), so problems can be seen instead of guessed
  const xlog = (event, detail = {}) => ask({ type: "ext_log", event, platform: rentPlatformOf(location.hostname), path: location.pathname, ...detail });

  async function clickThroughInbox(platform, dom, mine) {
    const { known } = await ask({ type: "inbox_cache", platform }) || {};
    const cache = known || {};
    const links = [];
    const matches = (e) => bestApplication(mine, e);
    const record = async (sig, entry) => {
      cache[sig] = entry;
      ask({ type: "inbox_cache", platform, learned: { [sig]: entry } });
      ask({ type: "task_alive" });
      const app = matches(entry);
      const hit = !!app;
      xlog("inbox_conversation", { sig: sig.slice(0, 80), ad: entry.ad, title: (entry.title || "").slice(0, 80), price: entry.price || "", hit });
      if (hit) {
        const link = { href: entry.href, text: `${entry.title} ${entry.price || ""}`.trim(), ad: entry.ad, source_id: app.source_id };
        links.push(link);
        await ask({ type: "thread_link_found", platform, links: [link] }); // linked now, read on the next round
      }
    };
    // we're on a conversation (we just went there, or the site reloads on click): record it first
    if (isThreadPage(platform)) {
      const active = dom.inboxActive ? document.querySelector(dom.inboxActive) : null;
      const sig = dom.inboxSig ? inboxSig(active, dom) : location.pathname;
      await waitFor(() => { const c = conversationListing(platform, dom); return c.ad || c.title; }, 9000, 300);
      const here = conversationListing(platform, dom);
      if (sig && !cache[sig]) {
        if (here.ad || here.title) await record(sig, { href: location.href, ...here });
        else { cache[sig] = { href: location.href, ad: "", title: "" }; ask({ type: "inbox_cache", platform, learned: { [sig]: cache[sig] } }); xlog("inbox_unidentified", { sig }); }
      }
    }
    let items = [...document.querySelectorAll(dom.inboxItem)];
    if (items.every((it) => cache[inboxSig(it, dom)] && !(dom.listingPrice && !cache[inboxSig(it, dom)].price))) { // all known: load older ones
      await loadWholeInbox(dom);
      items = [...document.querySelectorAll(dom.inboxItem)];
    }
    ask({ type: "task_alive" });
    items = items.slice(0, 100).sort((a, b) => Number(isUnread(b)) - Number(isUnread(a))); // unread (= answers?) first
    const stale = (e) => dom.listingPrice && e && !e.price && !e.ad; // learned before the rent was read
    const todo = items.filter((it) => { const sg = inboxSig(it, dom); return sg && (!cache[sg] || stale(cache[sg])); });
    xlog("inbox_scan", { items: items.length, unread: items.filter(isUnread).length, todo: todo.length, known: Object.keys(cache).length });
    for (const item of items) {
      const sig = inboxSig(item, dom);
      const app = sig && cache[sig] ? matches(cache[sig]) : null;
      if (app) links.push({ href: cache[sig].href, text: cache[sig].title, ad: cache[sig].ad, source_id: app.source_id });
    }
    const next = todo[0];
    if (next) {
      const anchor = next.querySelector("a[href]");
      if (anchor) { // go straight to the conversation's address: works whatever the site does on click
        ask({ type: "task_alive" });
        location.assign(new URL(anchor.getAttribute("href"), location.href).href);
        return null; // the page reloads; this scan continues there
      }
      // no address (La Carte des Colocs): click each one and read it in place
      for (const item of todo) {
        const sig = inboxSig(item, dom);
        const before = location.href;
        const old = conversationListing(platform, dom);
        (item.querySelector(".chat_cell_top_container") || item).click();
        await waitFor(() => {
          if (location.href === before) return false;
          const now = conversationListing(platform, dom);
          return (now.ad && now.ad !== old.ad) || (now.title && now.title !== old.title);
        }, 8000, 300);
        await sleep(400);
        const now = conversationListing(platform, dom);
        if (isThreadPage(platform) && (now.ad || now.title)) await record(sig, { href: location.href, ...now });
        else xlog("inbox_click_failed", { sig: sig.slice(0, 80), url_changed: location.href !== before });
      }
    }
    xlog("inbox_done", { links: links.length });
    sendDebugOutline(platform, "inbox", !links.length);
    return links.slice(0, 100);
  }

  async function alreadyContacted(detail) {
    const platform = ctx.job.platform;
    const onThread = isThreadPage(platform);
    banner("You're already in contact with them: rent doesn't send it again ✓", "ok");
    await ask({ type: "result", status: "already_contacted", detail, loggedIn: true, threadUrl: onThread ? location.href : "" });
    if (onThread) await reportThread(platform);
  }

  // ---------------------------------------------------------------- entry point

  async function main() {
    let c = await ask({ type: "context" });
    for (let i = 0; i < 3 && c.mode === "idle" && document.readyState !== "complete"; i++) { await sleep(800); c = await ask({ type: "context" }); }
    ctx = c;
    const platform = (c.job && c.job.platform) || c.platform || rentPlatformOf(location.hostname);
    // the site refuses the page (cookies too big): clean them and load it again, whatever we came here for.
    // Not right after Send: that page is never loaded twice, the job ends as "uncertain" below.
    if (headersTooBig() && !(c.mode === "job" && c.phase === "send_clicked")) {
      const label = RENT_PLATFORMS[platform]?.label || location.hostname;
      if (await fixCookies(label)) return;
      const detail = `${label} refuses this browser: its cookies are too big. Clear the site's cookies in the browser, then try again.`;
      if (c.mode === "job") await result("failed", detail);
      else if (c.mode === "reply") await replyResult(c.task, "failed", detail);
      else if (c.mode === "sync" || c.mode === "inbox") await ask({ type: "task_done" });
      else if (c.mode === "check") await ask({ type: "check_result", platform: c.platform, status: "unknown" });
      return;
    }
    if (c.mode === "job") {
      try { await runJob(); } catch (e) { await result("failed", `Extension error: ${e && e.message}`); }
      return;
    }
    if (c.mode === "reply") {
      try { await runReply(c.task); } catch (e) { await replyResult(c.task, "failed", `Extension error: ${e && e.message}`); }
      return;
    }
    if (c.mode === "sync") {
      try { await runSync(c.task); } catch (_) { ask({ type: "task_done" }); }
      return;
    }
    if (c.mode === "inbox") {
      try { await runInbox(c.task, c.applied); } catch (_) { ask({ type: "task_done" }); }
      return;
    }
    if (c.mode === "check") {
      await sleep(3500);
      if (anubisRunning()) await waitFor(() => !anubisRunning(), 20000, 1000);
      let status = loginState();
      if (status === null) status = "connected"; // we opened an account page and weren't sent to a login form
      await ask({ type: "check_result", platform: c.platform, status });
      return;
    }
    // idle: you're just browsing; tell rent if you're logged in or not (debounced in the background).
    // Conservative: a password field alone (e.g. "change my password") doesn't mean logged out.
    if (!platform || platform === "mse") return;
    await sleep(2500);
    if (captchaPresent()) return;
    const status = genericLoginState() || (loginPageByUrl() && passwordVisible() ? "logged_out" : null);
    if (status) ask({ type: "login_state", platform, status });
    if (/messag|conversation|discussion|inbox/i.test(location.pathname)) sendDebugOutline(platform, isThreadPage(platform) ? "thread" : "inbox", false);
    // you opened a conversation yourself: if it's about a flat you applied to, keep rent up to date
    if (isThreadPage(platform) && findMessageBox()) {
      await waitThreadLoaded(platform, 10000);
      const { messages } = scrapeThread([], platform);
      const info = threadInfo(platform);
      if (messages.length && aboutApplied(c.applied, info)) {
        ask({ type: "thread", report: { platform, url: location.href, ad_urls: info.ad_urls, titles: info.titles, messages } });
      }
    }
  }

  main();
})();
