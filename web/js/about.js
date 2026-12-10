/**
 * Masar About & Product Inquiry Page Controller
 * Runs the smooth traceability animation in the hero banner and handles
 * public "Request More Information" contact form submissions.
 */

document.addEventListener('DOMContentLoaded', () => {
  if (window.TraceabilityBg) {
    window.TraceabilityBg.start('about-hero-canvas', {
      density: 0.9,
      showLabels: true,
      dimOverlay: 0.30
    });
  }

  const form = document.getElementById('about-contact-form');
  if (form) {
    form.addEventListener('submit', handleAboutContactSubmit);
  }
});

async function handleAboutContactSubmit(e) {
  e.preventDefault();

  const fullName = (document.getElementById('contact-full-name')?.value || '').trim();
  const email = (document.getElementById('contact-email')?.value || '').trim();
  const organization = (document.getElementById('contact-organization')?.value || '').trim();
  const phone = (document.getElementById('contact-phone')?.value || '').trim();
  const interest = (document.getElementById('contact-interest')?.value || 'Product Overview').trim();
  const message = (document.getElementById('contact-message')?.value || '').trim();

  const errBox = document.getElementById('contact-form-error');
  const okBox = document.getElementById('contact-form-success');
  const submitBtn = document.getElementById('contact-submit-btn');

  if (errBox) {
    errBox.classList.add('hidden');
    errBox.textContent = '';
  }
  if (okBox) {
    okBox.classList.add('hidden');
    okBox.textContent = '';
  }

  if (!fullName || !email || !organization || !message) {
    if (errBox) {
      errBox.textContent = 'Please complete all required fields before submitting.';
      errBox.classList.remove('hidden');
    }
    return;
  }

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span>Sending Inquiry...</span>';
  }

  try {
    const resp = await fetch('/api/v1/public/contact', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      },
      body: JSON.stringify({
        full_name: fullName,
        email: email,
        organization: organization,
        phone: phone,
        interest: interest,
        message: message
      })
    });

    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      throw new Error(data.error || `Unable to submit inquiry (HTTP ${resp.status})`);
    }

    if (okBox) {
      const refCode = data.id ? ` (Reference: ${String(data.id).slice(0, 8).toUpperCase()})` : '';
      okBox.textContent = (data.message || 'Thank you! Your inquiry has been received.') + refCode;
      okBox.classList.remove('hidden');
    }
    e.target.reset();
  } catch (err) {
    if (errBox) {
      errBox.textContent = err.message || 'Failed to submit inquiry. Please try again.';
      errBox.classList.remove('hidden');
    }
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = '<span>Request Information</span><span>→</span>';
    }
  }
}
