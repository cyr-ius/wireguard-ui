import { PeerStatus, WireGuardStatus } from '../../core/models/api.models';
import {
  formatAge,
  formatBytes,
  formatRate,
  handshakeAge,
  interfaceRate,
  peerRates,
  visiblePeers,
} from './peers';

const NOW = 1_700_000_000;

const PEERS: PeerStatus[] = [
  {
    public_key: 'AAA',
    name: 'alice',
    endpoint: '10.0.0.1:51820',
    allowed_ips: '10.8.0.2/32',
    latest_handshake: NOW - 125,
    transfer_rx: 1_572_864,
    transfer_tx: 0,
  },
  { public_key: 'BBB', allowed_ips: '10.8.0.3/32', transfer_rx: 0, transfer_tx: 0 },
  {
    public_key: 'CCC',
    name: 'Bob',
    endpoint: '10.0.0.9:51820',
    allowed_ips: '10.8.0.4/32',
    latest_handshake: NOW - 9,
    transfer_rx: 921_600,
    transfer_tx: 0,
  },
];

function reading(timestamp: number, rx: number, tx: number): WireGuardStatus {
  return {
    state: 'running',
    timestamp,
    interfaces: [
      {
        name: 'wg0',
        managed: true,
        running: true,
        peers: [{ public_key: 'AAA', transfer_rx: rx, transfer_tx: tx }],
      },
      {
        name: 'wg1',
        managed: false,
        running: true,
        peers: [{ public_key: 'AAA', transfer_rx: 0, transfer_tx: 0 }],
      },
    ],
  };
}

describe('peers', () => {
  it('formats sizes, rates and ages', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1_572_864)).toBe('1.50 MiB');
    expect(formatRate(2560)).toBe('2.5 KiB/s');
    expect(formatRate(0)).toBe('—');
    expect(formatRate(undefined)).toBe('—');
    expect(formatAge(handshakeAge(PEERS[0], NOW))).toBe('2 minutes, 5 seconds ago');
    expect(formatAge(93_600)).toBe('1 day, 2 hours ago');
    expect(formatAge(handshakeAge(PEERS[1], NOW))).toBe('—');
  });

  it('sorts by value, not by text', () => {
    const byHandshake = visiblePeers(PEERS, '', '', { column: 'latest_handshake', order: 'asc' });
    const byReceived = visiblePeers(PEERS, '', '', { column: 'transfer_rx', order: 'desc' });
    const byName = visiblePeers(PEERS, '', '', { column: 'name', order: 'asc' });

    expect(byHandshake.map(p => p.public_key)).toEqual(['CCC', 'AAA', 'BBB']);
    expect(byReceived.map(p => p.public_key)).toEqual(['AAA', 'CCC', 'BBB']);
    expect(byName.map(p => p.public_key)).toEqual(['BBB', 'AAA', 'CCC']);
  });

  it('filters by text, name included, and by handshake', () => {
    const sort = { column: 'public_key', order: 'asc' } as const;

    expect(visiblePeers(PEERS, '10.8.0.4', '', sort).map(p => p.public_key)).toEqual(['CCC']);
    expect(visiblePeers(PEERS, 'ALI', '', sort).map(p => p.public_key)).toEqual(['AAA']);
    expect(visiblePeers(PEERS, '', 'never', sort).map(p => p.public_key)).toEqual(['BBB']);
    expect(visiblePeers(PEERS, '', 'seen', sort).map(p => p.public_key)).toEqual(['AAA', 'CCC']);
  });

  it('computes rates per interface from two readings', () => {
    const before = reading(NOW, 1000, 2000);
    const after = reading(NOW + 10, 11_240, 2000);

    const rates = peerRates(before, after);

    expect(rates.get('wg0/AAA')).toEqual({ rx: 1024, tx: 0 });
    expect(rates.get('wg1/AAA')).toEqual({ rx: 0, tx: 0 });
    expect(interfaceRate(after.interfaces[0], rates)).toEqual({ rx: 1024, tx: 0 });
  });

  it('has no rate on the first reading or after a counter reset', () => {
    const after = reading(NOW + 10, 10, 10);

    expect(peerRates(undefined, after).size).toBe(0);
    const reset = peerRates(reading(NOW, 1000, 1000), after);
    expect(reset.get('wg0/AAA')).toBeNull();
    expect(interfaceRate(after.interfaces[0], reset)).toBeNull();
    expect(peerRates(after, after).size).toBe(0);
  });
});
