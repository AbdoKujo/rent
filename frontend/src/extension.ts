// Talk to the rent browser extension (if installed) through its bridge content script.
// The bridge is only present on localhost and on the rent server the browser is paired with.

import { useQuery } from "@tanstack/react-query";

export interface ExtHello {
  installed: boolean; version?: string; browser?: string; paired?: boolean; pairedElsewhere?: boolean; email?: string | null; error?: string;
}

let seq = 0;

export function extCall<T = Record<string, any>>(type: string, payload?: unknown, timeoutMs = 2500): Promise<T & { error?: string }> {
  return new Promise((resolve) => {
    const id = `rent-${Date.now()}-${++seq}`;
    const onMessage = (ev: MessageEvent) => {
      if (ev.source !== window || ev.origin !== window.location.origin) return;
      const d = ev.data;
      if (!d || d.source !== "rent-ext" || d.id !== id) return;
      window.removeEventListener("message", onMessage);
      clearTimeout(timer);
      resolve(d);
    };
    const timer = setTimeout(() => {
      window.removeEventListener("message", onMessage);
      resolve({ error: "no-extension" } as T & { error: string });
    }, timeoutMs);
    window.addEventListener("message", onMessage);
    window.postMessage({ source: "rent-app", id, type, payload }, window.location.origin);
  });
}

export const bridgePresent = () => !!document.documentElement.dataset.rentExtension;

/** Is the extension installed in THIS browser, and paired with this rent server? */
export function useExtensionHere() {
  return useQuery({
    queryKey: ["extHello"],
    queryFn: async (): Promise<ExtHello> => {
      if (!bridgePresent()) return { installed: false };
      const r = await extCall<ExtHello>("hello");
      return r.error ? { installed: false } : { ...r, installed: true };
    },
    refetchInterval: 15_000,
  });
}
