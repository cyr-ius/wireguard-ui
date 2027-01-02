import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { WireGuardClient } from '../../../core/models/api.models';
import { ClientFormModalComponent } from './client-form-modal.component';

const CLIENT: WireGuardClient = {
  id: 1,
  name: 'laptop',
  email: 'laptop@example.com',
  public_key: 'PUBLIC',
  preshared_key: '',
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

  it('does not offer the generation when editing a client', () => {
    render(CLIENT);

    expect(checkbox()).toBeNull();
    expect(placeholder()).toBe('Leave empty to skip');
  });
});
