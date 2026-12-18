import { InterfaceStatus, PeerStatus, WireGuardStatus } from '../../core/models/api.models';
import { SortState } from '../../shared/components/sort-header/sort-state';

export const PEER_SORT_COLUMNS = [
  'name',
  'public_key',
  'endpoint',
  'allowed_ips',
  'latest_handshake',
  'transfer_rx',
  'transfer_tx',
] as const;
export type PeerSortColumn = (typeof PEER_SORT_COLUMNS)[number];

/** `seen`: the peer completed a handshake; `never`: it did not. */
export type HandshakeFilter = '' | 'seen' | 'never';

/** Transfer rate of a peer or an interface, in bytes per second. */
export interface Rate {
  rx: number;
  tx: number;
}

/** Rates by `rateKey`; null when unknown for this reading (new peer, counter reset). */
export type PeerRates = ReadonlyMap<string, Rate | null>;

const UNITS = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];

const DURATIONS: [string, number][] = [
  ['year', 31_536_000],
  ['week', 604_800],
  ['day', 86_400],
  ['hour', 3600],
  ['minute', 60],
  ['second', 1],
];

/** `bytes` in the largest binary unit that keeps it at 1 or more: [value, unit]. */
function scale(bytes: number): [number, string] {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit++;
  }
  return [value, UNITS[unit]];
}

/** Bytes as "1.23 MiB". */
export function formatBytes(bytes: number): string {
  const [value, unit] = scale(bytes);
  return unit === 'B' ? `${value} B` : `${value.toFixed(2)} ${unit}`;
}

/** Bytes per second as "1.2 KiB/s"; "—" when unknown or idle. */
export function formatRate(bytesPerSecond: number | undefined): string {
  if (!bytesPerSecond || bytesPerSecond < 1) return '—';
  const [value, unit] = scale(bytesPerSecond);
  return `${unit === 'B' ? Math.round(value) : value.toFixed(1)} ${unit}/s`;
}

/** Seconds since the latest handshake of `peer` at `now`; Infinity if it never completed one. */
export function handshakeAge(peer: PeerStatus, now: number): number {
  return peer.latest_handshake ? Math.max(0, now - peer.latest_handshake) : Infinity;
}

/** An age as `wg show` writes it: "1 minute, 3 seconds ago"; "—" for Infinity. */
export function formatAge(seconds: number): string {
  if (seconds === Infinity) return '—';
  let rest = Math.floor(seconds);
  if (rest === 0) return 'Now';
  const parts: string[] = [];
  for (const [unit, size] of DURATIONS) {
    const count = Math.floor(rest / size);
    if (count > 0) {
      parts.push(`${count} ${unit}${count > 1 ? 's' : ''}`);
      rest -= count * size;
    }
    if (parts.length === 2) break;
  }
  return `${parts.join(', ')} ago`;
}

/** Key of a peer in `PeerRates`: a public key may appear on several interfaces. */
export function rateKey(iface: InterfaceStatus, peer: PeerStatus): string {
  return `${iface.name}/${peer.public_key}`;
}

/**
 * Rates of every peer of `current`, from the counters of the `previous` reading.
 * A peer absent before, or whose counters went down (interface restarted), has
 * no rate for this reading.
 */
export function peerRates(
  previous: WireGuardStatus | undefined,
  current: WireGuardStatus | undefined
): PeerRates {
  const rates = new Map<string, Rate | null>();
  const elapsed = previous && current ? current.timestamp - previous.timestamp : 0;
  if (!previous || !current || elapsed <= 0) return rates;

  const before = new Map<string, PeerStatus>();
  for (const iface of previous.interfaces) {
    for (const peer of iface.peers) before.set(rateKey(iface, peer), peer);
  }
  for (const iface of current.interfaces) {
    for (const peer of iface.peers) {
      const key = rateKey(iface, peer);
      const old = before.get(key);
      const rx = old ? peer.transfer_rx - old.transfer_rx : -1;
      const tx = old ? peer.transfer_tx - old.transfer_tx : -1;
      rates.set(key, rx < 0 || tx < 0 ? null : { rx: rx / elapsed, tx: tx / elapsed });
    }
  }
  return rates;
}

/** Sum of the known rates of the peers of `iface`; null when none is known. */
export function interfaceRate(iface: InterfaceStatus, rates: PeerRates): Rate | null {
  const known = iface.peers
    .map(peer => rates.get(rateKey(iface, peer)))
    .filter((rate): rate is Rate => !!rate);
  if (known.length === 0) return null;
  return known.reduce((total, rate) => ({ rx: total.rx + rate.rx, tx: total.tx + rate.tx }), {
    rx: 0,
    tx: 0,
  });
}

function sortKey(peer: PeerStatus, column: PeerSortColumn): number | string {
  switch (column) {
    case 'latest_handshake':
      // Most recent first in ascending order; never at the end.
      return peer.latest_handshake ? -peer.latest_handshake : Infinity;
    case 'transfer_rx':
    case 'transfer_tx':
      return peer[column];
    default:
      return (peer[column] ?? '').toLowerCase();
  }
}

/** Peers matching `search` (name, key, endpoint or allowed IPs) and `handshake`, sorted by `sort`. */
export function visiblePeers(
  peers: readonly PeerStatus[],
  search: string,
  handshake: HandshakeFilter,
  sort: SortState<PeerSortColumn>
): PeerStatus[] {
  const needle = search.trim().toLowerCase();
  const direction = sort.order === 'asc' ? 1 : -1;
  return peers
    .filter(peer => {
      const seen = !!peer.latest_handshake;
      if (handshake === 'seen' && !seen) return false;
      if (handshake === 'never' && seen) return false;
      if (!needle) return true;
      return [peer.name, peer.public_key, peer.endpoint, peer.allowed_ips].some(field =>
        (field ?? '').toLowerCase().includes(needle)
      );
    })
    .sort((a, b) => {
      const left = sortKey(a, sort.column);
      const right = sortKey(b, sort.column);
      if (left === right) return 0;
      return (left < right ? -1 : 1) * direction;
    });
}
