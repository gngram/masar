/**
 * AboutPage — public marketing/architecture page & contact inquiry form.
 * Fixes input IDs (`contact-full-name` & `contact-organization`), restores inline error/success
 * banners with 8-char uppercase reference code, button loading state, and backdrop density.
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { TraceabilityBackdrop } from '../gui/TraceabilityBackdrop.js';
import { toast } from '../gui/ToastNotifier.js';

export class AboutPage {
  init() {
    new TraceabilityBackdrop('about-hero-canvas', { density: 0.9 }).start();
    const form = document.getElementById('contact-inquiry-form');
    if (!form) return;
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const getVal = (id) => document.getElementById(id)?.value?.trim() || '';
      const errEl = document.getElementById('contact-form-error');
      const okEl = document.getElementById('contact-form-success');
      const btn = document.getElementById('contact-submit-btn');
      errEl?.classList.add('hidden');
      okEl?.classList.add('hidden');

      const payload = {
        full_name: getVal('contact-full-name') || getVal('contact-name'),
        email: getVal('contact-email'),
        organization: getVal('contact-organization') || getVal('contact-org'),
        phone: getVal('contact-phone'),
        interest: getVal('contact-interest') || 'Product Overview',
        message: getVal('contact-message'),
      };

      if (!payload.full_name || !payload.email || !payload.organization || !payload.message) {
        if (errEl) {
          errEl.textContent = 'Please complete all required fields (Name, Email, Organization, and Message).';
          errEl.classList.remove('hidden');
        }
        return;
      }

      if (btn) {
        btn.disabled = true;
        btn.textContent = 'Sending Inquiry...';
      }
      try {
        const res = await defaultServerClient.post('/public/contact', payload);
        const ref = res?.id ? ` (Reference: ${String(res.id).slice(0, 8).toUpperCase()})` : '';
        const msg = `${res?.message || 'Inquiry submitted successfully.'}${ref}`;
        if (okEl) {
          okEl.textContent = msg;
          okEl.classList.remove('hidden');
        }
        toast.show(msg, 'success');
        form.reset();
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message || 'Failed to submit inquiry.';
          errEl.classList.remove('hidden');
        }
        toast.show(err.message, 'error');
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = 'Send Inquiry';
        }
      }
    });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new AboutPage().init();
});
