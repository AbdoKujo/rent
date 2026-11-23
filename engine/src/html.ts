/**
 * HTML parsing that works in any JavaScript runtime (an extension's service worker has no DOMParser).
 * `textOf` reproduces BeautifulSoup's `get_text(sep)`, which the Python parsers were written against: every text
 * node joined with `sep`, whitespace-only ones included, script / style / template content left out.
 */
import { HTMLElement, Node, NodeType, TextNode, parse } from "node-html-parser";

export type El = HTMLElement;

export function parseHtml(html: string): El {
  return parse(html, { comment: false, blockTextElements: { script: true, style: true, noscript: true, pre: true } });
}

const NOT_TEXT = new Set(["script", "style", "template"]);

function collect(node: Node, out: string[]): void {
  for (const child of node.childNodes) {
    if (child.nodeType === NodeType.TEXT_NODE) out.push((child as TextNode).text);
    else if (child.nodeType === NodeType.ELEMENT_NODE) {
      const tag = (child as HTMLElement).rawTagName?.toLowerCase();
      if (!tag || !NOT_TEXT.has(tag)) collect(child, out);
    }
  }
}

export function textOf(el: El | null | undefined, sep = ""): string {
  if (!el) return "";
  const out: string[] = [];
  collect(el, out);
  return out.join(sep);
}

/** The element's direct children that are elements with this tag (BeautifulSoup `find_all(tag, recursive=False)`). */
export function childElements(el: El, tag: string): El[] {
  return el.childNodes.filter(
    (c): c is El => c.nodeType === NodeType.ELEMENT_NODE && (c as El).rawTagName?.toLowerCase() === tag,
  );
}

/** The nearest ancestor with this tag, the element itself excluded (BeautifulSoup `find_parent`). */
export function parentWithTag(el: El, tag: string): El | null {
  let p = el.parentNode as El | null;
  while (p) {
    if (p.rawTagName?.toLowerCase() === tag) return p;
    p = p.parentNode as El | null;
  }
  return null;
}

/** The raw text inside an element (a <script>'s JSON). */
export function rawTextOf(el: El | null | undefined): string {
  return el ? el.childNodes.map((c) => (c.nodeType === NodeType.TEXT_NODE ? (c as TextNode).rawText : "")).join("") : "";
}
