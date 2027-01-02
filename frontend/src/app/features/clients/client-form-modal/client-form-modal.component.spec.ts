import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { WireGuardClient } from '../../../core/models/api.models';
import { ClientFormModalComponent } from './client-form-modal.component';

const CLIENT: WireGuardClient = {
  id: 1,
  name: 'laptop',
  email: 'laptop@example.com',
  public_key: 'PUBLIC',
  preshared_key_set: false,
  allocated_ips: '10.0.0.2/32',
  allowed_ips: ['0.0.0.0/0'],
  use_server_dns: true,
  enabled: true,
};

describe('ClientFormModalComponent preshared key', () => {
  let fixture: ComponentFixture<ClientFormModalComponent>;

  function render(client: WireGuardClient | null): void {
    fixture = TestBed.createComponent(ClientFormModalComponent);
    fixture.componentRef.setInput('client', client);
    fixture.detectChanges();
  }

  function checkbox(): HTMLInputElement | null {
    return fixture.nativeElement.querySelector('#clients-generate-preshared-key');
  }

  function placeholder(): string {
    return fixture.nativeElement.querySelector('#clients-preshared-key').placeholder;
  }

  function hint(): string | undefined {
    return fixture.nativeElement.querySelector('#clients-preshared-key-hint')?.textContent.trim();
  }

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('follows the generation checkbox on creation', () => {
    render(null);
    expect(placeholder()).toBe('Leave empty to auto-generate');

    checkbox()?.click();
    fixture.detectChanges();
    expect(placeholder()).toBe('Leave empty to skip');

    checkbox()?.click();
    fixture.detectChanges();
    expect(placeholder()).toBe('Leave empty to auto-generate');
  });

  it('says what saving a new client does with the key', () => {
    render(null);
    expect(hint()).toContain('A key is generated when you save.');

    checkbox()?.click();
    fixture.detectChanges();
    expect(hint()).toBe('No preshared key will be used.');

    const input: HTMLInputElement = fixture.nativeElement.querySelector('#clients-preshared-key');
    input.value = 'my-key';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(hint()).toBe('Your key will be used.');
  });

  it('does not offer the generation when editing a client', () => {
    render(CLIENT);

    expect(checkbox()).toBeNull();
    expect(hint()).toBeUndefined();
    expect(placeholder()).toBe('Leave empty to skip');
  });

  it.each([
    { remove: false, sent: undefined },
    { remove: true, sent: '' },
  ])('sends the preshared key only to change it (remove: $remove)', async ({ remove, sent }) => {
    render({ ...CLIENT, preshared_key_set: true });
    expect(placeholder()).toBe('Saved — leave blank to keep it');
    if (remove) {
      fixture.nativeElement.querySelector('#clients-remove-preshared-key').click();
      fixture.detectChanges();
    }

    fixture.nativeElement.querySelector('form').dispatchEvent(new Event('submit'));
    await fixture.whenStable();

    const request = TestBed.inject(HttpTestingController).expectOne(r => r.method === 'PATCH');
    expect(request.request.body.preshared_key).toBe(sent);
    expect(request.request.body.name).toBe('laptop');
  });
});
