import { PeerStatus } from '../../core/models/api.models';
import { handshakeAge, transferBytes, visiblePeers } from './peers';

const PEERS: PeerStatus[] = [
  {
    public_key: 'AAA',
    endpoint: '10.0.0.1:51820',
    allowed_ips: '10.8.0.2/32',
    latest_handshake: '2 minutes, 5 seconds ago',
    transfer_rx: '1.50 MiB',
  },
  { public_key: 'BBB', allowed_ips: '10.8.0.3/32' },
  {
    public_key: 'CCC',
    endpoint: '10.0.0.9:51820',
    allowed_ips: '10.8.0.4/32',
    latest_handshake: '9 seconds ago',
    transfer_rx: '900 KiB',
  },
];

describe('peers', () => {
  it('reads wg show durations and sizes as numbers', () => {
    expect(handshakeAge('1 day, 2 hours ago')).toBe(93_600);
    expect(handshakeAge(undefined)).toBe(Infinity);
    expect(transferBytes('2 KiB')).toBe(2048);
    expect(transferBytes(undefined)).toBe(-1);
  });

  it('sorts by value, not by text', () => {
    const byHandshake = visiblePeers(PEERS, '', '', {
      column: 'latest_handshake',
      order: 'asc',
    });
    const byReceived = visiblePeers(PEERS, '', '', { column: 'transfer_rx', order: 'desc' });

    expect(byHandshake.map(p => p.public_key)).toEqual(['CCC', 'AAA', 'BBB']);
    expect(byReceived.map(p => p.public_key)).toEqual(['AAA', 'CCC', 'BBB']);
  });

  it('filters by text and by handshake', () => {
    const sort = { column: 'public_key', order: 'asc' } as const;

    expect(visiblePeers(PEERS, '10.8.0.4', '', sort).map(p => p.public_key)).toEqual(['CCC']);
    expect(visiblePeers(PEERS, '', 'never', sort).map(p => p.public_key)).toEqual(['BBB']);
    expect(visiblePeers(PEERS, '', 'seen', sort).map(p => p.public_key)).toEqual(['AAA', 'CCC']);
  });
});
