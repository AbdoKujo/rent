import type { Connector } from "../types";
import { crous } from "./crous";
import { lacartedescolocs } from "./lacartedescolocs";
import { leboncoin } from "./leboncoin";
import { lokaviz } from "./lokaviz";
import { pap } from "./pap";

export const CONNECTORS: Record<string, Connector> = { crous, lokaviz, leboncoin, pap, lacartedescolocs };
export { crous, lokaviz, leboncoin, pap, lacartedescolocs };
