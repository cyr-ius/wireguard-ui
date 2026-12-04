import { PeerStatus } from '../../core/models/api.models';
import { SortState } from '../../shared/components/sort-header/sort-state';

export const PEER_SORT_COLUMNS = [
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

const UNIT_BYTES: Record<string, number> = {
  B: 1,
  KiB: 1024,
  MiB: 1024 ** 2,
  GiB: 1024 ** 3,
  TiB: 1024 ** 4,
};

const DURATION_SECONDS: Record<string, number> = {
  second: 1,
  minute: 60,
  hour: 3600,
  day: 86_400,
  week: 604_800,
  year: 31_536_000,
};

/** Bytes of a `wg show` transfer such as "1.23 MiB"; -1 when absent or unreadable. */
export function transferBytes(value: string | undefined): number {
  const match = /^([\d.]+)\s*(\w+)$/.exec(value?.trim() ?? '');
  if (!match || !(match[2] in UNIT_BYTES)) return -1;
  return Number(match[1]) * UNIT_BYTES[match[2]];
}

/**
 * Age in seconds of a `wg show` handshake such as "1 minute, 3 seconds ago";
 * Infinity when the peer never completed one.
 */
export function handshakeAge(value: string | undefined): number {
  const text = value?.trim().toLowerCase() ?? '';
  if (!text) return Infinity;
  if (text === 'now') return 0;
  let seconds = 0;
  let found = false;
  for (const [, count, unit] of text.matchAll(/(\d+)\s+(second|minute|hour|day|week|year)s?/g)) {
    seconds += Number(count) * DURATION_SECONDS[unit];
    found = true;
  }
  return found ? seconds : Infinity;
}

function sortKey(peer: PeerStatus, column: PeerSortColumn): number | string {
  switch (column) {
    case 'latest_handshake':
      return handshakeAge(peer.latest_handshake);
    case 'transfer_rx':
      return transferBytes(peer.transfer_rx);
    case 'transfer_tx':
      return transferBytes(peer.transfer_tx);
    default:
      return (peer[column] ?? '').toLowerCase();
  }
}

/** Peers matching `search` (key, endpoint or allowed IPs) and `handshake`, sorted by `sort`. */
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
      const seen = handshakeAge(peer.latest_handshake) !== Infinity;
      if (handshake === 'seen' && !seen) return false;
      if (handshake === 'never' && seen) return false;
      if (!needle) return true;
      return [peer.public_key, peer.endpoint, peer.allowed_ips].some(field =>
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
