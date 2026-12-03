import { DOCUMENT } from '@angular/common';
import { inject, Injectable, Renderer2, RendererFactory2 } from '@angular/core';

/** Saves a file on the user's computer, through the Angular renderer. */
@Injectable({ providedIn: 'root' })
export class DownloadService {
  private readonly document = inject(DOCUMENT);
  private readonly renderer: Renderer2 = inject(RendererFactory2).createRenderer(null, null);

  /** Save `content` (text or a Blob) as `filename`. */
  saveBlob(content: Blob | string, filename: string, type = 'text/plain'): void {
    const blob = content instanceof Blob ? content : new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    try {
      this.saveUrl(url, filename);
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  /** Save the resource at `url` (same origin, blob: or data:) as `filename`. */
  saveUrl(url: string, filename: string): void {
    const link = this.renderer.createElement('a') as HTMLAnchorElement;
    this.renderer.setAttribute(link, 'href', url);
    this.renderer.setAttribute(link, 'download', filename);
    this.renderer.appendChild(this.document.body, link);
    link.click();
    this.renderer.removeChild(this.document.body, link);
  }
}
