// ─── Authentication ──────────────────────────────────────────────────────────

export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface PasswordChangeRequest {
  current_password: string;
  new_password: string;
}

// ─── Users & Roles ───────────────────────────────────────────────────────────

export interface Role {
  id: number;
  name: string;
  description?: string;
  permissions?: string;
}

export interface User {
  id: number;
  username: string;
  email: string;
  first_name?: string;
  last_name?: string;
  active: boolean;
  auth_source?: string;
  must_change_password?: boolean;
  roles: Role[];
}

export interface UserCreate {
  username: string;
  email: string;
  first_name?: string;
  last_name?: string;
  password: string;
  role_ids: number[];
  active: boolean;
}

export interface UserUpdate {
  email?: string;
  first_name?: string;
  last_name?: string;
  active?: boolean;
  role_ids?: number[];
  password?: string;
}

// ─── WireGuard Server ─────────────────────────────────────────────────────────

export interface WireGuardServer {
  id: number;
  address: string;
  listen_port: number;
  /** A private key is saved; the API never returns it */
  private_key_set: boolean;
  public_key: string;
  postup?: string;
  postdown?: string;
  updated_at?: string;
}

export interface ServerCreate {
  address: string;
  listen_port: number;
  /** Blank keeps the saved key */
  private_key?: string;
  public_key: string;
  postup?: string;
  postdown?: string;
}

export interface KeyPair {
  private_key: string;
  public_key: string;
}

// ─── WireGuard Clients ────────────────────────────────────────────────────────

export interface WireGuardClient {
  id: number;
  name: string;
  email: string;
  public_key: string;
  /** A preshared key is saved; only the client configuration contains it */
  preshared_key_set: boolean;
  allocated_ips: string;
  allowed_ips: string[];
  use_server_dns: boolean;
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface ClientCreate {
  name: string;
  email: string;
  allocated_ips: string;
  allowed_ips: string[];
  use_server_dns: boolean;
  enabled: boolean;
  preshared_key?: string;
  /** Generate a preshared key when none is given */
  generate_preshared_key: boolean;
  /** Whether to send config email on creation */
  send_email: boolean;
  /** Language for the email template: en, fr, es */
  email_language: string;
}

export interface ClientUpdate {
  name?: string;
  email?: string;
  allocated_ips?: string;
  allowed_ips?: string[];
  use_server_dns?: boolean;
  enabled?: boolean;
  /** Omitted: keep the saved key. Empty: remove it. */
  preshared_key?: string;
}

export interface ClientConfig {
  config: string;
  client_id: number;
  /** Base64-encoded PNG QR code image */
  qr_code_base64?: string;
}

export interface SendClientEmailRequest {
  /** Language code: en, fr, es */
  language: string;
}

export interface SuggestIpResponse {
  suggested_ip: string | null;
}

// ─── Settings ─────────────────────────────────────────────────────────────────

export interface GlobalSettings {
  id: number;
  endpoint_address: string | null;
  dns_servers: string[] | null;
  mtu: number | null;
  persistent_keepalive: number | null;
  maintenance_mode: boolean;
  default_email_language: string;
  updated_at?: string;
}

export interface SettingsUpdate {
  endpoint_address?: string | null;
  dns_servers?: string[] | null;
  mtu?: number | null;
  persistent_keepalive?: number | null;
  maintenance_mode?: boolean;
}

// ─── SMTP Settings ─────────────────────────────────────────────────────────────

export interface SmtpSettings {
  smtp_server: string | null;
  smtp_port: number | null;
  smtp_username: string | null;
  smtp_from: string | null;
  smtp_from_name: string | null;
  smtp_tls: boolean;
  smtp_ssl: boolean;
  smtp_verify: boolean;
  default_email_language: string;
  smtp_configured: boolean;
  smtp_password_set: boolean;
  /** Field → environment variable that sets it (the field is read-only). */
  locked: Record<string, string>;
}

export interface SmtpSettingsUpdate {
  smtp_server?: string | null;
  smtp_port?: number | null;
  smtp_username?: string | null;
  smtp_password?: string | null;
  smtp_from?: string | null;
  smtp_from_name?: string | null;
  smtp_tls: boolean;
  smtp_ssl: boolean;
  smtp_verify: boolean;
  default_email_language: string;
}

export interface SmtpTestRequest {
  recipient: string;
}

// ─── OIDC ─────────────────────────────────────────────────────────────────────

export interface OidcAdminSettings {
  enabled: boolean;
  oidc_only: boolean;
  issuer: string;
  client_id: string;
  client_secret: string;
  redirect_uri: string;
  post_logout_redirect_uri: string;
  response_type: string;
  scope: string;
}

/** OIDC settings in force, as returned by the API: the client secret never is. */
export interface OidcAdminSettingsResponse extends Omit<OidcAdminSettings, 'client_secret'> {
  client_secret_set: boolean;
  /** Field → environment variable that sets it (the field is read-only). */
  locked: Record<string, string>;
}

export interface OidcAuthorizeResponse {
  authorization_url: string;
}

export interface OidcPublicConfig {
  enabled: boolean;
  oidc_only: boolean;
  issuer: string;
  client_id: string;
  redirect_uri: string;
  post_logout_redirect_uri: string;
  response_type: string;
  scope: string;
  authorization_endpoint: string;
  end_session_endpoint: string;
}

// ─── Status ───────────────────────────────────────────────────────────────────

export interface PeerStatus {
  public_key: string;
  /** Client name; sent to administrators only. */
  name?: string | null;
  endpoint?: string | null;
  allowed_ips?: string | null;
  /** Unix time of the latest handshake; null if none. */
  latest_handshake?: number | null;
  /** Bytes received since the interface came up. */
  transfer_rx: number;
  /** Bytes sent since the interface came up. */
  transfer_tx: number;
}

export interface InterfaceStatus {
  name: string;
  /** The interface WireGuardUI configures (wg0); the others are read-only. */
  managed: boolean;
  running: boolean;
  public_key?: string | null;
  listen_port?: number | null;
  peers: PeerStatus[];
}

export interface WireGuardStatus {
  /** State of the managed interface. */
  state: 'running' | 'stopped' | 'error';
  /** Server Unix time of the reading. */
  timestamp: number;
  interfaces: InterfaceStatus[];
}

export interface IPAddressInfo {
  name: string;
  ip_address: string;
}

export interface AppVersionResponse {
  repository: string;
  version: string;
  update_check_enabled: boolean;
}

// ─── App config ───────────────────────────────────────────────────────────────

export interface AppConfigResponse {
  api_keys_enabled: boolean;
}

// ─── Audit log ────────────────────────────────────────────────────────────────

export interface AuditLogEntry {
  id: number;
  created_at: string;
  action: string;
  actor_username?: string | null;
  target?: string | null;
  details?: string | null;
  ip_address?: string | null;
  success: boolean;
}

/** Columns the API sorts the user list by. */
export const USER_SORT_COLUMNS = ['username', 'email', 'auth_source', 'active'] as const;
export type UserSortColumn = (typeof USER_SORT_COLUMNS)[number];

/** Columns the API sorts the audit log by. */
export const AUDIT_SORT_COLUMNS = [
  'created_at',
  'action',
  'actor_username',
  'target',
  'ip_address',
  'success',
] as const;
export type AuditSortColumn = (typeof AUDIT_SORT_COLUMNS)[number];

/** Page, sort and filters of a list request; empty filters are not sent. */
export interface ListQuery<C extends string> {
  limit: number;
  offset: number;
  sort: C;
  order: 'asc' | 'desc';
  search?: string;
}

export interface UserListQuery extends ListQuery<UserSortColumn> {
  active?: boolean;
  role?: string;
}

export interface AuditListQuery extends ListQuery<AuditSortColumn> {
  success?: boolean;
}

/** A page of users and the total count. */
export interface UserPage {
  items: User[];
  total: number;
}

/** A page of clients, the total count and how many clients are enabled. */
export interface ClientPage {
  items: WireGuardClient[];
  total: number;
  enabled: number;
}

export interface AuditLogPage {
  items: AuditLogEntry[];
  total: number;
}

// ─── Personal Access Tokens ──────────────────────────────────────────────────

export type PatDuration = '7d' | '30d' | '90d' | '1y' | 'unlimited';

export interface PatCreate {
  name: string;
  duration: PatDuration;
}

export interface Pat {
  id: number;
  name: string;
  token_prefix: string;
  created_at: string;
  expires_at?: string | null;
  last_used_at?: string | null;
  revoked: boolean;
}

export interface PatCreateResponse {
  token: string;
  pat: Pat;
}
