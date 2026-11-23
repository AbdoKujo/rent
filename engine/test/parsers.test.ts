/**
 * The TypeScript parsers against the real pages saved from each platform (backend/tests/fixtures), compared field by
 * field with what the Python parsers make of the same pages (test/expected, written by the Python edition).
 * When a platform changes its page: save the new page, regenerate the expected output, fix both editions.
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parseItem } from "../src/connectors/crous";
import { parseResult } from "../src/connectors/lacartedescolocs";
import { parseAd, payload } from "../src/connectors/leboncoin";
import { parseSearch as lokavizSearch } from "../src/connectors/lokaviz";
import { parseDetail, parseSearch as papSearch, totalOf } from "../src/connectors/pap";
import { findPostalCode, parisDatetime, parseFrDate, parseNumber } from "../src/parsing";
import { searchQuery, type ListingData } from "../src/types";

const here = dirname(fileURLToPath(import.meta.url));
const fixture = (name: string) => readFileSync(join(here, "../../backend/tests/fixtures", name), "utf-8");
const expected = (name: string) => JSON.parse(readFileSync(join(here, "expected", `${name}.json`), "utf-8"));
const plain = (items: ListingData[]) => items.map(({ raw: _, ...rest }) => rest);

describe("helpers", () => {
  it("reads numbers, dates and postcodes like the Python edition", () => {
    expect(parseNumber("1 200,50 €")).toBe(1200.5);
    expect(parseNumber("13" + String.fromCharCode(0xa0) + "m²")).toBe(13);
    expect(parseNumber("Loyer : 800 €")).toBe(800);
    expect(parseNumber("1.200 €")).toBe(1200);
    expect(parseNumber("aucun")).toBeNull();
    expect(parseFrDate("Publié le 09 novembre 2026")).toBe("2026-11-09");
    expect(parseFrDate("09/11/2026")).toBe("2026-11-09");
    expect(parseFrDate("12/2029")).toBe("2029-12-01");
    expect(parseFrDate("31/02/2026")).toBeNull();
    expect(findPostalCode("Paris 18E")).toBe("75018");
    expect(findPostalCode("Paris 5è arrondissement")).toBe("75005");
    expect(findPostalCode("Studio, 75011 Paris")).toBe("75011");
  });

  it("turns Paris wall-clock times into UTC, summer and winter", () => {
    expect(parisDatetime("2026-11-09 23:32:13")).toBe("2026-11-09T22:32:13Z");
    expect(parisDatetime("2026-07-01 12:00:00")).toBe("2026-07-01T10:00:00Z");
    expect(parisDatetime("2026-11-22T14:03:11.000+01:00")).toBe("2026-11-22T13:03:11Z");
    expect(parisDatetime("2026-11-09")).toBe("2026-11-08T23:00:00Z");
    expect(parisDatetime("2026-10-25 02:30:00")).toBe("2026-10-25T00:30:00Z"); // the autumn hour that happens twice
    expect(parisDatetime("None")).toBeNull();
  });
});

describe("parsers on real platform pages", () => {
  it("Crous", () => {
    const items = JSON.parse(fixture("crous_search.json")).results.items;
    expect(plain(items.map((i: any) => parseItem(i, 48)))).toEqual(expected("crous"));
    expect(plain(items.map((i: any) => parseItem(i, 48, "room_in_coloc")))).toEqual(expected("crous_coloc"));
  });

  it("Lokaviz", () => {
    expect(plain(lokavizSearch(fixture("lokaviz_search.html")))).toEqual(expected("lokaviz"));
  });

  it("PAP search and listing page", () => {
    const html = fixture("pap_search.html");
    expect(plain(papSearch(html))).toEqual(expected("pap_search"));
    expect(totalOf(html)).toBe(45);
    const detail = parseDetail(fixture("pap_detail.html"), "https://www.pap.fr/annonces/appartement-paris-17e-75017-r465202016");
    expect(plain([detail!])).toEqual(expected("pap_detail"));
  });

  it("La Carte des Colocs, listed and promoted", () => {
    const body = JSON.parse(fixture("lcdc_list_results.json"));
    const all = [...JSON.parse(body.results), ...JSON.parse(body.featured || "[]")].filter((i: any) => i.relative_url && i.id != null);
    expect(plain(all.map(parseResult))).toEqual(expected("lcdc"));
  });

  it("Leboncoin", () => {
    const ads = ["lbc_apartment.json", "lbc_coloc.json"].map((f) => JSON.parse(fixture(f)));
    expect(plain(ads.map(parseAd))).toEqual(expected("lbc"));
  });
});

describe("Leboncoin search body", () => {
  it("is the one the Python edition sends", () => {
    const places = [
      { locationType: "department", department_id: "75", region_id: "12" },
      { locationType: "city", city: "Clichy", zipcode: "92110", label: "Clichy (92110)", department_id: "92", region_id: "12" },
    ];
    const flat = searchQuery({ kind: "solo_apartment", max_rent: 1050, min_surface: 9 });
    expect(payload(flat, places)).toEqual({
      filters: {
        category: { id: "10" }, enums: { ad_type: ["offer"], real_estate_type: ["1", "2"] }, keywords: { text: null },
        location: { locations: places }, ranges: { price: { min: 0, max: 1050 }, square: { min: 9, max: 1000 } },
      },
      limit: 35, limit_alu: 3, offset: 0, disable_total: true, extend: true, listing_source: "direct-search",
      sort_by: "time", sort_order: "desc",
    });
    const room = searchQuery({ kind: "room_in_coloc", max_rent: 1050, min_surface: 9 });
    expect(payload(room, places, 2)).toMatchObject({
      filters: { category: { id: "11" }, enums: { ad_type: ["offer"] }, ranges: { price: { min: 0, max: 1050 } } },
      offset: 35, listing_source: "pagination",
    });
  });
});
