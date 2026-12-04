import { DOCUMENT } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { DownloadService } from './download.service';

describe('DownloadService', () => {
  it('clicks a temporary link carrying the file name, then removes it', () => {
    const service = TestBed.inject(DownloadService);
    const body = TestBed.inject(DOCUMENT).body;
    const clicked: { href: string | null; download: string | null }[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      clicked.push({ href: this.getAttribute('href'), download: this.getAttribute('download') });
    });

    service.saveUrl('data:image/png;base64,AAAA', 'peer-qrcode.png');

    expect(clicked).toEqual([{ href: 'data:image/png;base64,AAAA', download: 'peer-qrcode.png' }]);
    expect(body.querySelector('a[download]')).toBeNull();
    click.mockRestore();
  });
});
