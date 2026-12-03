// Typed client for the FastAPI backend (/api). The browser extension, the future mobile app
// and Telegram bot use the same API. The dashboard authenticates with an httpOnly session cookie.

export type ProfileKind = "room_in_coloc" | "solo_apartment" | "group_apartment" | "student_residence";
export type ApplyMode = "off" | "assisted" | "auto";

export interface Reason { kind: "+" | "-" | "x" | "·" | "?"; text: string }
export type Pillar = "price" | "travel" | "comfort";
export interface Breakdown {
  pillars: { key: Pillar; label: string; score: number; weight: number; detail: string; unknown: boolean }[];
  adjust: { points: number; text: string }[]; caps: { cap: number; text: string }[]; base: number; final: number;
}
export interface Match {
  profile_id: number; score: number; passed: boolean; reasons: Reason[];
  verify: boolean; near: boolean; breakdown: Breakdown | null;
}

export interface RentControl {
  year: number; quartier: string | null; arrondissement: number | null; rooms_used: number;
  epoch: string | null; ref_m2: number; max_m2: [number, number]; min_m2: number;
  rent_excl_charges: number; rent_m2: number; legal_max_rent_excl_charges: number; over_by: number;
  status: "ok" | "maybe_over" | "over" | "suspiciously_low"; assumptions: string[];
}

export interface Listing {
  id: number; source: string; source_id: string; url: string; title: string; description: string;
  listing_type: string; price: number | null; charges: number | null; charges_included: boolean | null;
  deposit: number | null; agency_fees: number | null; surface: number | null; rooms: number | null;
  bedrooms: number | null; furnished: boolean | null; housemates: number | null; city: string | null;
  postal_code: string | null; address: string | null; lat: number | null; lon: number | null;
  geo_precision: "exact" | "street" | "area" | "unknown";
  available_from: string | null; available_to: string | null; published_at: string | null;
  owner_type: string | null; owner_name: string | null; phone: string | null; images: string[];
  dpe: string | null; building_year: number | null; extra: Record<string, any>;
  first_seen_at: string; last_seen_at: string; first_seen_via: string; seen_via: string[];
  price_history: { at: string; price: number }[]; rent_control: RentControl | null;
  scam_score: number; scam_reasons: string[]; ai: Record<string, any> | null; ai_status: string;
  duplicate_of_id: number | null; status: "new" | "seen" | "favorite" | "hidden"; notes: string;
  matches: Match[]; best_score: number | null; application_id: number | null; application_status: string | null;
  ai_provider: string | null; commute: Record<string, Commute> | null;
  verify: boolean; nearly: boolean; travel_week_minutes: number | null;
  /** may be this same flat: same area, rent and size, a text that can't tell (with your application, if any) */
  maybe_same: { id: number; source: string; url: string; title: string; application_status: string | null }[];
}

export interface Commute {
  name: string; minutes: number | null; km: number; mode: "transit" | "estimate"; approx: boolean;
  summary: string | null; transfers?: number; max_minutes: number | null; weight: number;
  via?: "transit" | "bike" | "walk" | null; band?: Band; visits?: number; favorite?: boolean;
  transit_minutes?: number | null; bike_minutes?: number | null; walk_minutes?: number | null;
}
export type Band = "day" | "evening" | "night";

export interface MapItem {
  id: number; lon: number; lat: number; precision: "exact" | "street" | "area" | "unknown"; area: string | null;
  price: number | null; surface: number | null; score: number | null; source: string; title: string; image: string | null;
  postal_code: string | null; city: string | null; type: string; status: string; scam: number;
  commute: { minutes: number; name: string; mode: string } | null; first_seen_at: string;
}

export interface Guarantor {
  type: "visale" | "parent" | "family" | "friend" | "employer" | "garantme" | "cautioneo" | "unkle" | "other";
  name: string; relation: string; situation: string; monthly_income: number | null; dossierfacile_url: string;
}

export interface Place {
  id: number; name: string; address: string; max_minutes: number | null; weight: number; lat: number | null; lon: number | null;
  visits_per_week: number; band: Band; favorite: boolean; resolved?: string | null;
}
export type PlaceInput = Omit<Place, "id" | "lat" | "lon" | "weight" | "resolved">;

/** Set once for every search, never sent to anyone. */
export interface Identity { gender: "any" | "female" | "male"; status: "any" | "student" | "employee"; age: number | null }
export interface Travel { bike: boolean; bike_night: boolean; walk_max: number }
export interface Preferences {
  priorities: Pillar[]; exclude: Record<string, boolean>; features: Record<string, FeatureWish>; default_budget: number | null;
}

export interface AIModel { id: string; free?: boolean | null; json_schema?: boolean | null; context?: number | null }
export interface AIProvider {
  id: number; kind: string; label: string; name: string; base_url: string; default_base_url: string; key_hint: string;
  has_key: boolean; enabled: boolean; priority: number; extract_model: string; draft_model: string; auto_model: string | null;
  calls: number; failures: number; input_tokens: number; output_tokens: number; last_used_at: string | null;
  last_error: string | null; cooling_until: string | null; models: AIModel[]; free: string; signup: string;
}
export type AICatalog = Record<string, { label: string; base_url: string; signup: string; free: string; needs_key: boolean }>

export type FeatureWish = "must" | "nice" | "avoid";
export interface Criteria {
  min_rent?: number | null; max_charges?: number | null; charges_included?: boolean; max_deposit?: number | null;
  no_agency_fees?: boolean; landlord?: "any" | "private" | "agency"; types?: string[]; max_surface?: number | null;
  max_rooms?: number | null; min_floor?: number | null; max_floor?: number | null; max_dpe?: string | null;
  within_rent_cap?: boolean; max_scam_score?: number | null; require_photos?: boolean; max_age_hours?: number | null;
  available_by?: string | null; lease?: "any" | "long" | "short"; max_housemates?: number | null;
  gender?: "any" | "female" | "male"; features?: Record<string, FeatureWish>;
  exclude?: Record<string, boolean>; priorities?: Pillar[] | null; custom?: PrefBlock[];
}
export type PrefBlock = "exclude" | "features" | "priorities";
export interface Sector { name: string; budget: number; postal_codes: string[]; communes: string[]; zones: string[] }
export interface PreviewItem {
  id: number; title: string; price: number | null; surface: number | null; source: string; type: string;
  postal_code: string | null; score: number; first_seen_at: string; url: string;
}
export interface ProfilePreview {
  matches: number; verify: number; nearly: number; auto: string[]; needs_confirm: boolean; added: number;
  would_send: PreviewItem[]; catch_up: PreviewItem[]; catch_up_hours: number;
  sectors: { name: string | null; total: number; under: number }[];
}

export interface Profile {
  id: number; name: string; kind: ProfileKind; active: boolean; city: string; postal_codes: string[];
  communes: { code: string; name: string; postal_codes: string[]; center: [number, number]; bbox: number[]; dep?: string }[];
  zones: { name: string; ring: [number, number][] }[]; sectors: Sector[];
  bbox: Record<string, number> | null; max_rent: number | null; max_rent_per_person: number | null;
  min_surface: number | null; min_rooms: number | null; min_bedrooms: number | null; people_count: number;
  furnished: "any" | "yes" | "no"; move_in_by: string | null; min_lease_months: number | null;
  include_keywords: string[]; exclude_keywords: string[]; criteria: Criteria; sources: string[];
  source_overrides: Record<string, Record<string, any>>; notify_min_score: number;
  apply_modes: Record<string, ApplyMode>; daily_apply_limit: number; auto_min_score: number; template_id: number | null;
  applicant_ids: number[]; stats?: { matches: number; verify?: number; nearly?: number }; auto_armed_at?: string | null;
}
export type ProfileDraft = Omit<Profile, "id" | "stats" | "auto_armed_at">;
export type ProfileSave = ProfileDraft & { confirm_auto?: boolean; catch_up_ids?: number[] };

export interface Applicant {
  id: number; first_name: string; last_name: string; email: string; phone: string; age: number | null;
  situation: string; school_or_employer: string; program_or_job: string; monthly_income: number | null;
  guarantor_type: string; guarantor_income: number | null; guarantors: Guarantor[]; dossierfacile_url: string; about: string;
  languages: string[]; smoker: boolean | null; pets: boolean | null; is_primary: boolean;
}

export interface Doc {
  id: number; applicant_id: number | null; name: string; kind: string; url: string | null;
  sha256: string | null; size: number | null; mime: string | null; sensitive: boolean; has_file: boolean;
  created_at: string;
}

/** A shorter version of a template body, for message boxes with a length limit (PAP: 1 000 characters). */
export interface TemplateVersion { id: string; name: string; body: string; platforms: string[] }
export interface Template {
  id: number; name: string; kind: string; language: string; subject: string; body: string;
  versions: TemplateVersion[]; ai_personalize: boolean; updated_at: string;
  stats: Record<string, { sent: number; replies: number }>;
}
export type TemplateDraft = Omit<Template, "id" | "updated_at" | "stats">;
/** How long a message each platform's box takes (null = no limit known). */
export interface PlatformLimit { name: string; label: string; limit: number | null; source: string | null }
export interface TemplatePreview {
  rendered: string; ai: string | null; warnings: string[];
  versions: { version: string; name: string; weight: number; text: string }[];
  platforms: { platform: string; label: string; limit: number | null; version: string | null; name: string | null; weight: number }[];
}
export interface AppVersions {
  limit: number | null; platform_label: string; current: string; best: string | null;
  options: { version: string; name: string; platforms: string[]; weight: number; fits: boolean; current: boolean; reserved_elsewhere: boolean }[];
}
/** A message as a box counts it: each line break counts 2 (forms send CR LF). Same rule as the server and the extension. */
export const msgWeight = (t: string) => { const s = (t || "").replace(/\r\n/g, "\n"); return s.length + (s.match(/\n/g) || []).length; };

export interface Me { id: number; email: string; display_name: string; is_admin: boolean; created_at: string; local: boolean }
export interface AuthConfig { mode: "hosted" | "local"; allow_registration: boolean; password_reset: boolean }
export interface AuthSession { id: number; created_at: string; last_seen_at: string; ip: string; user_agent: string; current: boolean }

export interface Device {
  id: number; name: string; prefix: string; meta: { browser?: string; version?: string }; created_at: string;
  last_used_at: string | null; online: boolean;
}
export type ConnectionStatus = "connected" | "logged_out" | "captcha" | "blocked" | "error" | "unknown";
export interface PlatformConnection {
  platform: string; label: string; login_url: string | null; homepage: string; status: ConnectionStatus;
  account_label: string; has_saved_login: boolean; last_checked_at: string | null; last_error: string | null;
}

export interface AdminUser {
  id: number; email: string; display_name: string; is_admin: boolean; is_active: boolean; created_at: string;
  last_login_at: string | null; searches: number; sent: number;
}

export interface Application {
  id: number; listing_id: number; profile_id: number | null; mode: string;
  channel: string; status: string; subject: string; message: string; ai_generated: boolean;
  version: string; length: { weight: number; limit: number | null; over: boolean; platform_label: string } | null;
  fitting_version: string | null;
  ai_warnings: string[]; documents_shared: { name: string; url?: string; kind: string }[]; attempts: number;
  queued_at: string | null; claimed_at: string | null; dry_run: boolean; progress: string;
  error: string | null; result: { detail?: string; screenshots?: string[]; dry_run?: boolean; too_long?: boolean; note?: string };
  notes: string; history: { at: string; status: string; note: string }[]; created_at: string;
  sent_at: string | null; updated_at: string; listing: Listing | null;
}

export interface ConvMessage {
  id: number; direction: "in" | "out"; body: string; source: string; status: "received" | "queued" | "sending" | "sent" | "failed" | "draft";
  ai_generated: boolean; auto: boolean; error: string | null; sent_at: string | null; created_at: string;
}
export interface Conversation {
  id: number; platform: string; channel: "platform" | "email"; url: string; counterpart: string; subject: string; preview: string;
  status: "open" | "visit" | "closed"; auto_reply: boolean; auto_replies: number; visit: { at?: string | null; text?: string };
  has_reply: boolean; unread: number; last_message_at: string | null; last_incoming_at: string | null;
  application_id: number | null; application_status: string | null;
  listing: { id: number; title: string; url: string; price: number | null; surface: number | null; postal_code: string | null; city: string | null; image: string | null; source: string } | null;
  last_message: string; last_direction: "in" | "out"; pending: number;
}
export interface ConversationDetail {
  conversation: Conversation; messages: ConvMessage[]; draft: string; quick_replies: { label: string; body: string }[];
  ai_available: boolean; availability: string;
}
export interface ReplyPlan {
  intent: string; reply: string; visit_agreed: boolean; visit_text: string; visit_at: string | null; handover: boolean; handover_reason: string;
}

export interface Channel {
  id: number; kind: "inapp" | "ntfy" | "webhook" | "email"; name: string; enabled: boolean;
  config: Record<string, any>; profile_ids: number[]; min_score: number; event_types: string[];
}

export interface Notification {
  id: number; title: string; body: string; url: string | null; listing_id: number | null;
  level: string; read_at: string | null; created_at: string;
}

export interface Source {
  name: string; label: string; homepage: string; capabilities: string[]; notes: string;
  login_url: string | null; enabled: boolean; interval_seconds: number; consecutive_failures: number;
  last_run_at: string | null; last_success_at: string | null; last_error: string | null;
  last_error_kind: string | null; next_run_at: string | null; run_requested: boolean;
  health: "ok" | "degraded" | "down" | "offline" | "idle" | "disabled"; listings_total: number; listings_24h: number;
  email_only_7d: number;
  /** The last big checks only brought listings from part of the Paris arrondissements asked for. */
  coverage: { asked: string[]; seen: string[]; found: number } | null;
  recent_runs: { at: string; ok: boolean; found: number; new: number; matched: number; ms: number | null; error: string | null; trigger: string }[];
}

export interface Status {
  mode: "hosted" | "local"; worker_alive: boolean; ai_configured: boolean; ai_chain: string[];
  imap_configured: boolean; imap_error: string | null; prim_configured: boolean; prim_error: string | null;
  rent_control_year: number | null; sending_paused: boolean;
  extension: { paired: boolean; online: boolean };
  counts: { listings: number; listings_24h: number; applications: number; sent: number; unread: number };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** Called on any 401 (session expired, logged out elsewhere): the app shows the login screen. */
let unauthorized: () => void = () => {};
export const onUnauthorized = (fn: () => void) => { unauthorized = fn; };

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  // the custom header = CSRF protection: other websites can't send it with your cookie
  const headers: Record<string, string> = { "X-Requested-With": "rent" };
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, {
    method, headers, credentials: "same-origin",
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* not json */ }
    if (res.status === 401 && !path.startsWith("/auth/")) unauthorized();
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

const qs = (params: Record<string, unknown>) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") p.set(k, String(v)); });
  const s = p.toString();
  return s ? `?${s}` : "";
};

export type AIScope = "mine" | "app";

export const api = {
  authConfig: () => request<AuthConfig>("GET", "/auth/config"),
  me: () => request<Me>("GET", "/auth/me"),
  login: (email: string, password: string) => request<Me>("POST", "/auth/login", { email, password }),
  register: (email: string, password: string, display_name = "") => request<Me>("POST", "/auth/register", { email, password, display_name }),
  logout: () => request("POST", "/auth/logout"),
  forgot: (email: string) => request("POST", "/auth/forgot", { email }),
  reset: (token: string, password: string) => request<Me>("POST", "/auth/reset", { token, password }),
  changePassword: (current_password: string, new_password: string) => request("POST", "/auth/password", { current_password, new_password }),
  sessions: () => request<AuthSession[]>("GET", "/auth/sessions"),
  revokeSession: (id: number) => request("DELETE", `/auth/sessions/${id}`),
  deleteAccount: (email: string, password: string) => request("DELETE", "/auth/account", { email, password }),

  pairingCode: () => request<{ code: string; expires_in: number; app_url: string }>("POST", "/extension/pairing-code"),
  devices: () => request<Device[]>("GET", "/extension/devices"),
  revokeDevice: (id: number) => request("DELETE", `/extension/devices/${id}`),
  connections: () => request<PlatformConnection[]>("GET", "/extension/connections"),
  requestCheck: () => request("POST", "/extension/check"),

  adminOverview: () => request<{ users: number; active_7d: number; searches: number; listings: number; applications_sent_7d: number; extensions: number; problems: string[] }>("GET", "/admin/overview"),
  adminUsers: (q = "") => request<{ total: number; items: AdminUser[] }>("GET", `/admin/users${qs({ q })}`),
  adminPatchUser: (id: number, b: { is_active?: boolean; is_admin?: boolean }) => request("PATCH", `/admin/users/${id}`, b),
  adminSettings: () => request<Record<string, any>>("GET", "/admin/settings"),
  adminPatchSettings: (values: Record<string, unknown>) => request<Record<string, any>>("PATCH", "/admin/settings", values),

  status: () => request<Status>("GET", "/status"),
  settings: () => request<Record<string, any>>("GET", "/settings"),
  patchSettings: (values: Record<string, unknown>) => request<Record<string, any>>("PATCH", "/settings", { values }),
  stats: () => request<{ sources: Record<string, { listings: number; median_detection_min: number | null; samples: number }>; applications: Record<string, number> }>("GET", "/stats"),

  listings: (p: Record<string, unknown>) => request<{ items: Listing[]; total: number }>("GET", `/listings${qs(p)}`),
  listingsMap: (p: Record<string, unknown>) => request<{ items: MapItem[]; total: number; without_position: number }>("GET", `/listings/map${qs(p)}`),
  listing: (id: number) => request<Listing>("GET", `/listings/${id}`),
  patchListing: (id: number, body: Partial<Pick<Listing, "status" | "notes">>) => request<Listing>("PATCH", `/listings/${id}`, body),
  importUrl: (url: string) => request<Listing>("POST", "/listings/import", { url }),
  analyze: (id: number) => request<Listing>("POST", `/listings/${id}/analyze`),

  profiles: () => request<Profile[]>("GET", "/profiles"),
  profileFeatures: () => request<{ key: string; label: string }[]>("GET", "/profiles/features"),
  profileOptions: () => request<{ exclusions: { key: string; label: string }[]; pillars: { key: Pillar; label: string }[] }>("GET", "/profiles/options"),
  createProfile: (p: ProfileSave) => request<Profile>("POST", "/profiles", p),
  updateProfile: (id: number, p: ProfileSave) => request<Profile>("PUT", `/profiles/${id}`, p),
  duplicateProfile: (id: number) => request<Profile>("POST", `/profiles/${id}/duplicate`),
  previewProfile: (p: ProfileDraft, id: number | null) => request<ProfilePreview>("POST", `/profiles/preview${id ? `?profile_id=${id}` : ""}`, p),
  deleteProfile: (id: number) => request("DELETE", `/profiles/${id}`),

  applicants: () => request<Applicant[]>("GET", "/applicants"),
  createApplicant: (a: Partial<Applicant>) => request<Applicant>("POST", "/applicants", a),
  updateApplicant: (id: number, a: Partial<Applicant>) => request<Applicant>("PUT", `/applicants/${id}`, a),
  deleteApplicant: (id: number) => request("DELETE", `/applicants/${id}`),

  documents: () => request<Doc[]>("GET", "/documents"),
  uploadDocument: (fd: FormData) => request<Doc>("POST", "/documents/upload", fd, true),
  addLink: (b: { name: string; url: string; kind?: string; sensitive?: boolean; applicant_id?: number | null }) => request<Doc>("POST", "/documents/link", b),
  patchDocument: (id: number, b: Partial<Doc>) => request<Doc>("PATCH", `/documents/${id}`, b),
  deleteDocument: (id: number) => request("DELETE", `/documents/${id}`),

  templates: () => request<Template[]>("GET", "/templates"),
  placeholders: () => request<{ placeholders: string[] }>("GET", "/templates/placeholders"),
  createTemplate: (t: TemplateDraft) => request<Template>("POST", "/templates", t),
  updateTemplate: (id: number, t: TemplateDraft) => request<Template>("PUT", `/templates/${id}`, t),
  deleteTemplate: (id: number) => request("DELETE", `/templates/${id}`),
  previewTemplate: (id: number, b: { listing_id: number; profile_id?: number | null; use_ai?: boolean; body?: string; versions?: TemplateVersion[] }) =>
    request<TemplatePreview>("POST", `/templates/${id}/preview`, b),
  templateLimits: () => request<{ platforms: PlatformLimit[] }>("GET", "/templates/limits"),
  shortenTemplate: (id: number, body: string, limit: number) =>
    request<{ text: string; weight: number; warnings: string[] }>("POST", `/templates/${id}/shorten`, { body, limit }),

  applications: (status?: string) => request<Application[]>("GET", `/applications${qs({ status })}`),
  createApplication: (listing_id: number, profile_id?: number | null) => request<Application>("POST", "/applications", { listing_id, profile_id }),
  patchApplication: (id: number, b: Partial<Pick<Application, "subject" | "message" | "notes" | "status">>) => request<Application>("PATCH", `/applications/${id}`, b),
  regenerate: (id: number) => request<Application>("POST", `/applications/${id}/regenerate`),
  checkApplication: (id: number) => request<{ allowed: boolean; reason: string | null; extension_online: boolean; extension_paired: boolean }>("GET", `/applications/${id}/check`),
  sendApplication: (id: number, dry_run = false) => request<Application>("POST", `/applications/${id}/send`, { dry_run }),
  applicationVersions: (id: number) => request<AppVersions>("GET", `/applications/${id}/versions`),
  useVersion: (id: number, version: string) => request<Application>("POST", `/applications/${id}/version`, { version }),
  resendShort: (id: number) => request<Application>("POST", `/applications/${id}/resend-short`),
  tooLong: () => request<{ id: number; title: string; platform: string; platform_label: string; version: string; weight: number }[]>("GET", "/applications/too-long"),
  resendFitting: (ids: number[]) => request<{ queued: number }>("POST", "/applications/resend-fitting", { ids }),
  cancelApplication: (id: number) => request<Application>("POST", `/applications/${id}/cancel`),
  deleteApplication: (id: number) => request("DELETE", `/applications/${id}`),

  conversations: (all = false) => request<Conversation[]>("GET", `/conversations${all ? "?all=true" : ""}`),
  conversationUnread: () => request<{ count: number }>("GET", "/conversations/unread"),
  conversation: (id: number) => request<ConversationDetail>("GET", `/conversations/${id}`),
  readConversation: (id: number) => request("POST", `/conversations/${id}/read`),
  sendReply: (id: number, body: string, ai_generated = false) => request<ConvMessage>("POST", `/conversations/${id}/messages`, { body, ai_generated }),
  cancelReply: (id: number, messageId: number) => request("DELETE", `/conversations/${id}/messages/${messageId}`),
  suggestReply: (id: number) => request<ReplyPlan>("POST", `/conversations/${id}/suggest`),
  patchConversation: (id: number, b: { auto_reply?: boolean; status?: string; visit_text?: string; visit_at?: string | null }) =>
    request<Conversation>("PATCH", `/conversations/${id}`, b),

  channels: () => request<Channel[]>("GET", "/channels"),
  channelKinds: () => request<Record<string, { label: string; fields: string[] }>>("GET", "/channels/kinds"),
  createChannel: (c: Omit<Channel, "id">) => request<Channel>("POST", "/channels", c),
  updateChannel: (id: number, c: Omit<Channel, "id">) => request<Channel>("PUT", `/channels/${id}`, c),
  deleteChannel: (id: number) => request("DELETE", `/channels/${id}`),
  testChannel: (id: number) => request("POST", `/channels/${id}/test`),

  notifications: (p: { unread_only?: boolean; limit?: number } = {}) => request<Notification[]>("GET", `/notifications${qs(p)}`),
  unreadCount: () => request<{ count: number }>("GET", "/notifications/unread-count"),
  markRead: (id: number) => request("POST", `/notifications/${id}/read`),
  markAllRead: () => request("POST", "/notifications/read-all"),

  aiCatalog: () => request<AICatalog>("GET", "/ai/catalog"),
  aiDetect: (api_key: string) => request<{ kind: string | null; label: string | null }>("POST", "/ai/detect", { api_key }),
  aiProviders: (scope: AIScope = "mine") => request<AIProvider[]>("GET", `/ai/providers?scope=${scope}`),
  aiCreate: (b: { kind?: string | null; api_key?: string; base_url?: string; name?: string }, scope: AIScope = "mine") => request<AIProvider>("POST", `/ai/providers?scope=${scope}`, b),
  aiUpdate: (id: number, b: { kind?: string; name: string; api_key?: string | null; base_url: string; enabled: boolean; priority?: number; extract_model: string; draft_model: string }, scope: AIScope = "mine") =>
    request<AIProvider>("PUT", `/ai/providers/${id}?scope=${scope}`, b),
  aiDelete: (id: number, scope: AIScope = "mine") => request("DELETE", `/ai/providers/${id}?scope=${scope}`),
  aiReorder: (ids: number[], scope: AIScope = "mine") => request<AIProvider[]>("POST", `/ai/providers/reorder?scope=${scope}`, ids),
  aiModels: (id: number, scope: AIScope = "mine") => request<AIProvider>("POST", `/ai/providers/${id}/models?scope=${scope}`),
  aiTest: (id: number, scope: AIScope = "mine") => request<{ model: string; answer: Record<string, unknown>; ms: number; usage: { input: number; output: number } }>("POST", `/ai/providers/${id}/test?scope=${scope}`),
  aiReset: (id: number, scope: AIScope = "mine") => request<AIProvider>("POST", `/ai/providers/${id}/reset?scope=${scope}`),

  places: () => request<Place[]>("GET", "/places"),
  createPlace: (b: PlaceInput) => request<Place>("POST", "/places", b),
  updatePlace: (id: number, b: PlaceInput) => request<Place>("PUT", `/places/${id}`, b),
  deletePlace: (id: number) => request("DELETE", `/places/${id}`),

  sources: () => request<Source[]>("GET", "/sources"),
  patchSource: (name: string, b: { enabled?: boolean; interval_seconds?: number }) => request<Source>("PATCH", `/sources/${name}`, b),
  runSource: (name: string) => request<Source>("POST", `/sources/${name}/run`),
};

export const screenshotUrl = (name: string) => `/api/applications/screenshots/${encodeURIComponent(name)}`;
export const documentUrl = (id: number) => `/api/documents/${id}/file`;
