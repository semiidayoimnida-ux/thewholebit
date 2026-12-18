'use strict';

const $ = (id) => document.getElementById(id);
const TRANSPARENT_PIXEL =
  'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==';

const state = {
  account: null,
  accounts: [],
  messages: [],
  total: 0,
  selectedId: null,
  selectedMessage: null,
  showImages: false,
  view: 'home',
  qrPane: 'generator',
  qr: {
    available: true,
    png: true,
    jpeg: true,
    logo: true,
    module_drawers: [],
    color_masks: [],
    svg_drawers: [],
  },
  qrContent: 'url',
  qrDesign: 'style',
  qrLogo: null,
  qrLogoLabel: '',
  qrLogoCat: 'social',
  qrMaskImage: null,
  qrMaskStats: null,
  qrPattern: 'square',
  qrEyes: 'square',
  qrFrame: 'none',
  qrBlobUrl: null,
  qrTimer: null,
  qrSeq: 0,
  scanHistory: [],
  scanBusy: false,
  scanSeq: 0,
  scanPreviewUrl: null,
  zip: {
    pane: 'create',
    files: [],
    archive: null,
    filter: '',
    selected: null,
    previewUrl: null,
    busy: false,
  },
  vault: {
    initialized: false,
    unlocked: false,
    crypto: true,
    entries: [],
  },
  vaultGenerated: null,
  vaultRecoveryOpen: false,
  vaultBusy: false,
  messageMenuId: null,
  loading: false,
  refreshTimer: null,
  toastTimer: null,
};

// ------------------------------------------------------------------- theme

const THEME_KEY = 'twb-theme';
 
function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  const button = $('theme-toggle');
  if (!button) return;
  const target = next === 'light' ? 'dark' : 'light';
  const label = `Switch to ${target} mode`;
  button.setAttribute('aria-label', label);
  button.title = label;
  $('theme-glyph').textContent = next === 'light' ? '☾' : '☼';
  $('theme-label').textContent = next === 'light' ? 'Dark' : 'Light';
}

function initTheme() {
  let stored = null;
  try {
    stored = localStorage.getItem(THEME_KEY);
  } catch (error) {
    stored = null;
  }
  if (stored !== 'light' && stored !== 'dark') {
    stored =
      window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches
        ? 'light'
        : 'dark';
  }
  applyTheme(stored);
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  applyTheme(next);
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch (error) {
    /* storage is optional */
  }
}

// --------------------------------------------------------------------- API

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const type = response.headers.get('content-type') || '';
  let data = null;
  if (type.includes('application/json')) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    throw new Error((data && data.error) || `Request failed (HTTP ${response.status})`);
  }
  return data;
}

// ------------------------------------------------------------------- utils

function toast(message, kind = 'info') {
  const element = $('toast');
  element.textContent = message;
  element.className = `toast ${kind}`;
  element.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    element.hidden = true;
  }, 3600);
}

function confirmAction(message, { title = 'TWB-TempMail', confirmLabel = 'OK' } = {}) {
  const dialog = $('confirm-dialog');
  if (!dialog || dialog.open) return Promise.resolve(false);
  $('confirm-title').textContent = title;
  $('confirm-message').textContent = message;
  $('confirm-ok').textContent = confirmLabel;
  return new Promise((resolve) => {
    dialog.returnValue = 'cancel';
    dialog.addEventListener(
      'close',
      () => resolve(dialog.returnValue === 'confirm'),
      { once: true }
    );
    dialog.showModal();
  });
}

function setStatus(message) {
  $('status-line').textContent = message;
}

function updateFooterVisibility() {
  $('footer').hidden = state.view === 'home' || !state.account;
}

function hideMessageMenu() {
  const menu = $('message-menu');
  if (!menu) return;
  menu.hidden = true;
  state.messageMenuId = null;
  for (const row of document.querySelectorAll('.message-row.is-menu-target')) {
    row.classList.remove('is-menu-target');
  }
}

function showMessageMenu(event, id) {
  const menu = $('message-menu');
  if (!menu) return;
  hideMessageMenu();
  state.messageMenuId = id;
  const row = document.querySelector(`.message-row[data-id="${CSS.escape(id)}"]`);
  if (row) row.classList.add('is-menu-target');
  menu.hidden = false;
  const box = menu.getBoundingClientRect();
  const x = Math.min(event.clientX, window.innerWidth - box.width - 8);
  const y = Math.min(event.clientY, window.innerHeight - box.height - 8);
  menu.style.left = `${Math.max(8, x)}px`;
  menu.style.top = `${Math.max(8, y)}px`;
  const first = menu.querySelector('button');
  if (first) first.focus({ preventScroll: true });
}

function renderProviderOptions(providers) {
  const select = $('new-provider');
  if (!select) return;
  const list = (Array.isArray(providers) ? providers : [])
    .map((provider) => (
      typeof provider === 'string'
        ? { id: provider, label: provider }
        : { id: String(provider.id || ''), label: String(provider.label || provider.id || '') }
    ))
    .filter((provider) => provider.id);
  if (!list.length) return;
  const signature = list.map((provider) => `${provider.id}:${provider.label}`).join('|');
  if (select.dataset.signature === signature) return;
  const current = select.value;
  select.replaceChildren(
    ...list.map((provider) => new Option(provider.label, provider.id))
  );
  select.dataset.signature = signature;
  if (list.some((provider) => provider.id === current)) select.value = current;
}

function formatSize(bytes) {
  const value = Number(bytes) || 0;
  if (value <= 0) return '';
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function relativeTime(iso) {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const diff = Math.max(0, Date.now() - then);
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  if (diff < minute) return 'now';
  if (diff < hour) return `${Math.floor(diff / minute)}m`;
  if (diff < day) return `${Math.floor(diff / hour)}h`;
  if (diff < 7 * day) return `${Math.floor(diff / day)}d`;
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

function fullDate(iso) {
  if (!iso) return '';
  const value = new Date(iso);
  return Number.isNaN(value.getTime()) ? String(iso) : value.toLocaleString();
}

// ------------------------------------------------------------ QR workspace

function switchView(view) {
  const next = ['home', 'mail', 'qr', 'zip', 'vault'].includes(view) ? view : 'home';
  state.view = next;
  hideMessageMenu();
  for (const tab of document.querySelectorAll('[data-view]')) {
    const active = tab.dataset.view === next;
    tab.classList.toggle('is-active', active);
    tab.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  $('view-home').hidden = next !== 'home';
  $('view-mail').hidden = next !== 'mail';
  $('view-qr').hidden = next !== 'qr';
  $('view-zip').hidden = next !== 'zip';
  $('view-vault').hidden = next !== 'vault';
  $('topbar').hidden = next === 'home';
  updateFooterVisibility();
  $('page-title').textContent =
    next === 'qr' ? 'QR tools' : next === 'zip' ? 'ZipIt' : next === 'vault' ? 'PVault' : 'TMail';
  $('page-subtitle').textContent =
    next === 'qr'
      ? 'generate · scan · decode'
      : next === 'zip'
        ? 'create · open · preview'
        : next === 'vault'
          ? 'encrypted · local'
          : 'temporary email';
  document.title =
    next === 'home'
      ? 'TWB | (Multi-tool)'
      : next === 'qr'
        ? 'QR tools · The Whole Bit'
        : next === 'zip'
          ? 'ZipIt · The Whole Bit'
          : next === 'vault'
            ? 'PVault · The Whole Bit'
            : 'TMail · The Whole Bit';
  const favicon = $('favicon');
  if (favicon) {
    favicon.href =
      next === 'home'
        ? '/static/icons/home.png'
        : next === 'qr'
          ? '/static/icons/qr-code.png'
          : next === 'zip'
            ? '/static/icons/zip.png'
            : next === 'vault'
              ? '/static/icons/padlock.png'
              : '/static/icons/mail.png';
  }
  if (window.location.hash !== `#${next}`) {
    history.replaceState(null, '', `#${next}`);
  }
  if (next === 'qr') {
    if (state.qrPane === 'generator') scheduleQrPreview(0);
    else renderScanResults();
  } else if (next === 'vault') {
    loadVault();
  }
}

const QR_CONTENT_TYPES = ['url', 'text', 'email', 'phone', 'wifi', 'sms', 'location', 'event'];
const QR_MAIN_TYPES = ['url', 'text', 'email', 'wifi'];
const QR_TIPS = {
  url: 'A website link is the most common QR code.',
  text: 'The scanner shows exactly this text. No link handling is added.',
  email: 'Scanning opens a pre-filled email draft.',
  phone: 'Scanning offers to call this number.',
  wifi: 'Scanning joins the network without typing the password.',
  sms: 'Scanning opens a pre-filled text message.',
  location: 'Scanning opens the point in a maps app.',
  event: 'Scanning offers to add the event to a calendar.',
};

function setQrPane(pane) {
  state.qrPane = pane === 'scanner' ? 'scanner' : 'generator';
  for (const button of document.querySelectorAll('[data-qr-pane]')) {
    const active = button.dataset.qrPane === state.qrPane;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  $('qr-pane-generator').hidden = state.qrPane !== 'generator';
  $('qr-pane-scanner').hidden = state.qrPane !== 'scanner';
  if (state.qrPane === 'generator') scheduleQrPreview(0);
  else renderScanResults();
}

function setQrContent(type) {
  const next = QR_CONTENT_TYPES.includes(type) ? type : 'url';
  state.qrContent = next;
  for (const button of document.querySelectorAll('[data-qr-content]')) {
    if (!button.classList.contains('qr-content-tab')) continue;
    const active = button.dataset.qrContent === next;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  $('qr-more-btn').classList.toggle(
    'is-active',
    !QR_MAIN_TYPES.includes(next)
  );
  $('qr-more-btn').setAttribute(
    'aria-selected',
    QR_MAIN_TYPES.includes(next) ? 'false' : 'true'
  );
  for (const field of document.querySelectorAll('.qr-type-fields')) {
    field.hidden = field.dataset.qrType !== next;
  }
  $('qr-content-badge').textContent = next;
  $('qr-content-tip').textContent = QR_TIPS[next] || '';
  scheduleQrPreview(0);
}

function openQrMore() {
  const dialog = $('qr-more-dialog');
  if (typeof dialog.showModal === 'function') dialog.showModal();
  else dialog.setAttribute('open', '');
}

function closeQrMore() {
  const dialog = $('qr-more-dialog');
  if (dialog.open) dialog.close();
}

function setQrDesign(tab) {
  const next = ['style', 'frame', 'logo', 'colors'].includes(tab) ? tab : 'style';
  state.qrDesign = next;
  for (const button of document.querySelectorAll('[data-qr-design]')) {
    const active = button.dataset.qrDesign === next;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  for (const pane of document.querySelectorAll('[data-qr-design-pane]')) {
    pane.hidden = pane.dataset.qrDesignPane !== next;
  }
}

function normalizeLink(value) {
  const text = value.trim();
  if (!text) return '';
  const knownScheme = /^(https?:\/\/|mailto:|tel:|sms:|geo:)/i.test(text);
  const candidate = knownScheme ? text : `https://${text.replace(/^\/\//, '')}`;
  let url;
  try {
    url = new URL(candidate);
  } catch {
    throw new Error('Enter a domain such as example.com or a full URL.');
  }
  if (!knownScheme && !url.hostname.includes('.') && url.hostname !== 'localhost') {
    throw new Error('That does not look like a web address. Try example.com.');
  }
  return url.toString();
}

function wifiEscape(value) {
  return value.replace(/([\\;,:"])/g, '\\$1');
}

function icalDate(value) {
  if (!value) return '';
  const digits = value.replace(/[-:]/g, '');
  return digits.length === 13 ? `${digits}00` : digits;
}

function icalEscape(value) {
  return String(value)
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r?\n/g, '\\n');
}

function qrContentText() {
  const type = state.qrContent;
  if (type === 'url') {
    const value = $('qr-url').value.trim();
    return value ? normalizeLink(value) : '';
  }
  if (type === 'text') {
    return $('qr-text').value;
  }
  if (type === 'email') {
    const to = $('qr-email-to').value.trim();
    if (!to) return '';
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to)) {
      throw new Error('Enter a valid email address.');
    }
    const params = new URLSearchParams();
    const subject = $('qr-email-subject').value.trim();
    const body = $('qr-email-body').value;
    if (subject) params.set('subject', subject);
    if (body.trim()) params.set('body', body);
    const query = params.toString();
    return `mailto:${to}${query ? `?${query}` : ''}`;
  }
  if (type === 'phone') {
    const number = $('qr-phone').value.trim();
    if (!number) return '';
    const digits = number.replace(/[^\d+*#]/g, '');
    if (!digits.replace(/[^\d]/g, '')) {
      throw new Error('Enter a phone number that contains digits.');
    }
    return `tel:${digits}`;
  }
  if (type === 'wifi') {
    const ssid = $('qr-wifi-ssid').value;
    if (!ssid.trim()) return '';
    const security = $('qr-wifi-security').value;
    const password = $('qr-wifi-password').value;
    const hidden = $('qr-wifi-hidden').checked;
    let payload = `WIFI:T:${security};S:${wifiEscape(ssid)};`;
    if (security !== 'nopass' && password) {
      payload += `P:${wifiEscape(password)};`;
    }
    if (hidden) payload += 'H:true;';
    return `${payload};`;
  }
  if (type === 'sms') {
    const number = $('qr-sms-phone').value.trim();
    if (!number) return '';
    const message = $('qr-sms-message').value;
    return `SMSTO:${number}:${message}`;
  }
  if (type === 'location') {
    const lat = $('qr-location-lat').value.trim();
    const lng = $('qr-location-lng').value.trim();
    if (!lat && !lng) return '';
    if (!lat || !lng) {
      throw new Error('Enter both a latitude and a longitude.');
    }
    const latitude = Number(lat);
    const longitude = Number(lng);
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) {
      throw new Error('Latitude must be a number between -90 and 90.');
    }
    if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) {
      throw new Error('Longitude must be a number between -180 and 180.');
    }
    return `geo:${latitude},${longitude}`;
  }
  if (type === 'event') {
    const title = $('qr-event-title').value.trim();
    const start = icalDate($('qr-event-start').value);
    if (!title) return '';
    if (!start) {
      throw new Error('Choose a start date and time for the event.');
    }
    const end = icalDate($('qr-event-end').value);
    const lines = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//thewholebit//QR//EN',
      'BEGIN:VEVENT',
      'UID:thewholebit-qr@local',
      `SUMMARY:${icalEscape(title)}`,
    ];
    if (start) lines.push(`DTSTART:${start}`);
    if (end) lines.push(`DTEND:${end}`);
    const location = $('qr-event-location').value.trim();
    if (location) lines.push(`LOCATION:${icalEscape(location)}`);
    const description = $('qr-event-description').value.trim();
    if (description) lines.push(`DESCRIPTION:${icalEscape(description)}`);
    lines.push('END:VEVENT', 'END:VCALENDAR');
    return lines.join('\r\n');
  }
  return '';
}

function updateQrStyleRows() {
  const mask = $('qr-mask').value;
  $('qr-accent-row').hidden = mask === 'solid' || mask === 'image';
  $('qr-mask-image-wrap').hidden = mask !== 'image';
  $('qr-mask-hint').hidden = mask === 'solid';
}

function rgbLuminance(red, green, blue) {
  const channels = [red, green, blue].map((channel) => {
    const ratio = channel / 255;
    return ratio <= 0.03928 ? ratio / 12.92 : ((ratio + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function hexLuminance(hex) {
  const value = parseInt(hex.replace('#', ''), 16);
  return rgbLuminance(value >> 16 & 255, value >> 8 & 255, value & 255);
}

function setQrContrast(text, state) {
  const pill = $('qr-contrast');
  pill.classList.toggle('is-low', state === 'low');
  pill.classList.toggle('is-fair', state === 'fair');
  $('qr-contrast-text').textContent = text;
  // Mirror the warning on the code itself, like a scannability border.
  $('qr-image').classList.toggle('is-low-contrast', state === 'low');
}

function updateQrContrast() {
  const pill = $('qr-contrast');
  const image = $('qr-image');
  const hasQr = Boolean(image.getAttribute('src')) && !image.hidden;
  pill.hidden = !hasQr;
  if (!hasQr) {
    image.classList.remove('is-low-contrast');
    return;
  }
  const back = hexLuminance($('qr-back').value);
  const mask = $('qr-mask').value;
  let colours;
  if (mask === 'image') {
    if (!state.qrMaskStats) {
      setQrContrast('Contrast · add image', 'fair');
      return;
    }
    colours = [state.qrMaskStats.min, state.qrMaskStats.max];
  } else {
    colours = [hexLuminance($('qr-fill').value)];
    if (mask !== 'solid') colours.push(hexLuminance($('qr-accent').value));
  }
  const ratio = Math.min(
    ...colours.map((value) => {
      const light = Math.max(value, back);
      const dark = Math.min(value, back);
      return (light + 0.05) / (dark + 0.05);
    })
  );
  if (ratio >= 7) {
    setQrContrast('Contrast · good', 'good');
  } else if (ratio >= 4.5) {
    setQrContrast('Contrast · fair', 'fair');
  } else {
    setQrContrast('Contrast · bad', 'low');
  }
}

function analyseQrMask(data) {
  const image = new Image();
  image.onload = () => {
    if (state.qrMaskImage !== data) return;
    const size = 32;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    context.drawImage(image, 0, 0, size, size);
    const pixels = context.getImageData(0, 0, size, size).data;
    let min = 1;
    let max = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index + 3] < 8) continue;
      const value = rgbLuminance(pixels[index], pixels[index + 1], pixels[index + 2]);
      min = Math.min(min, value);
      max = Math.max(max, value);
    }
    state.qrMaskStats = max > 0 || min < 1 ? { min, max } : null;
    updateQrContrast();
  };
  image.onerror = () => {
    state.qrMaskStats = null;
    updateQrContrast();
  };
  image.src = data;
}

function qrPayload(format) {
  const text = qrContentText();
  if (!text.trim()) throw new Error('Add content to generate the QR code.');
  const colorMask = $('qr-mask').value;
  if (colorMask !== 'solid' && state.qr.png === false) {
    throw new Error('Gradients and image masks need Pillow. Install it to use this colour style.');
  }
  if (colorMask === 'image' && !state.qrMaskImage) {
    throw new Error('Choose a PNG or JPEG colour-mask image first.');
  }
  return {
    text,
    format,
    error_correction: $('qr-ec').value,
    box_size: Number($('qr-box').value) || 12,
    border: Number($('qr-border').value),
    fill_color: $('qr-fill').value,
    back_color: $('qr-back').value,
    color_mask: colorMask,
    accent_color: $('qr-accent').value,
    mask_image: state.qrMaskImage || undefined,
    logo: state.qrLogo || undefined,
    pattern: state.qrPattern,
    eyes: state.qrEyes,
    frame: state.qrFrame,
    frame_label: $('qr-frame-label').value.trim() || 'SCAN ME',
  };
}

function setQrError(message) {
  const box = $('qr-error');
  box.textContent = message || '';
  box.hidden = !message;
}

function revokeQrUrl() {
  if (state.qrBlobUrl) {
    URL.revokeObjectURL(state.qrBlobUrl);
    state.qrBlobUrl = null;
  }
}

function resetQrPreview() {
  revokeQrUrl();
  $('qr-image').removeAttribute('src');
  $('qr-image').hidden = true;
  $('qr-placeholder').hidden = false;
  $('qr-encoded-text').hidden = true;
  $('qr-badge').textContent = state.qr.available ? 'ready' : 'unavailable';
  updateQrContrast();
}

function scheduleQrPreview(delay = 300) {
  clearTimeout(state.qrTimer);
  state.qrTimer = setTimeout(renderQrPreview, delay);
}

async function qrResponse(payload) {
  const response = await fetch('/api/qr', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const type = response.headers.get('content-type') || '';
    let message = `Could not generate the QR code (HTTP ${response.status}).`;
    if (type.includes('application/json')) {
      try {
        const data = await response.json();
        if (data && data.error) message = data.error;
      } catch {
        /* keep the generic message */
      }
    }
    throw new Error(message);
  }
  return response.blob();
}

async function renderQrPreview() {
  if (!state.qr.available) return;
  updateQrContrast();

  let content = '';
  try {
    content = qrContentText();
  } catch (error) {
    resetQrPreview();
    setQrError(error.message);
    return;
  }
  if (!content.trim()) {
    setQrError('');
    resetQrPreview();
    return;
  }

  const token = ++state.qrSeq;
  try {
    // Raster previews show gradients, image masks and logos exactly as they
    // will download; SVG remains the fallback when Pillow is unavailable.
    const format = state.qr.png === false ? 'svg' : 'png';
    const payload = qrPayload(format);
    const blob = await qrResponse(payload);
    if (token !== state.qrSeq) return;

    revokeQrUrl();
    state.qrBlobUrl = URL.createObjectURL(blob);
    $('qr-image').src = state.qrBlobUrl;
    $('qr-image').hidden = false;
    $('qr-placeholder').hidden = true;
    $('qr-encoded-text').textContent = payload.text;
    $('qr-encoded-text').hidden = false;
    $('qr-badge').textContent = `${format.toUpperCase()} · ${(blob.size / 1024).toFixed(1)} KB`;
    setQrError('');
    updateQrContrast();
  } catch (error) {
    if (token !== state.qrSeq) return;
    resetQrPreview();
    setQrError(error.message);
    $('qr-badge').textContent = 'error';
  }
}

async function downloadQr(format) {
  try {
    const payload = qrPayload(format);
    const blob = await qrResponse(payload);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `TWB-QR.${format === 'jpeg' ? 'jpg' : format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    toast(`${format.toUpperCase()} downloaded`, 'success');
  } catch (error) {
    setQrError(error.message);
    toast(error.message, 'error');
  }
}

function applyQrAvailability() {
  const available = state.qr.available !== false;
  const raster = available && state.qr.png !== false;
  $('qr-unavailable').hidden = available;
  for (const control of $('qr-form').querySelectorAll('input, select, textarea')) {
    control.disabled = !available;
  }
  $('qr-download').disabled = !available;
  $('qr-mask-image').disabled = !raster;
  $('qr-logo').disabled = !raster || state.qr.logo === false;
  for (const button of document.querySelectorAll('.qr-logo')) {
    button.disabled = !raster || state.qr.logo === false;
  }
  for (const option of $('qr-mask').options) {
    option.disabled = !raster && option.value !== 'solid';
  }
  for (const option of $('qr-format').options) {
    option.disabled =
      !available ||
      (option.value !== 'svg' && (!raster || (option.value === 'jpeg' && state.qr.jpeg === false)));
  }
  if ($('qr-format').selectedOptions[0]?.disabled) {
    $('qr-format').value = raster ? 'png' : 'svg';
  }
  if (!raster) {
    $('qr-mask').value = 'solid';
    $('qr-mask-image').value = '';
    state.qrMaskImage = null;
    $('qr-mask-image-clear').hidden = true;
  }
  updateQrStyleRows();
  updateQrContrast();
  if (!available) {
    setQrError('');
    resetQrPreview();
  }
}

function defaultLogoHint() {
  return state.qr.logo === false
    ? 'Logo embedding needs Pillow. Install it to add a logo.'
    : 'A logo raises error correction to H automatically. Maximum 2 MB.';
}

function setQrLogo(data, label, meta) {
  state.qrLogo = data || null;
  state.qrLogoLabel = label || '';
  const selected = $('qr-logo-selected');
  if (!data) {
    selected.hidden = true;
    $('qr-logo-preview').removeAttribute('src');
    $('qr-logo-hint').textContent = defaultLogoHint();
    scheduleQrPreview(0);
    return;
  }
  $('qr-logo-preview').src = data;
  $('qr-logo-name').textContent = label || 'Logo';
  $('qr-logo-size').textContent = meta || '';
  selected.hidden = false;
  $('qr-logo-hint').textContent = 'Error correction is raised to H automatically. Maximum 2 MB.';
  scheduleQrPreview(0);
}

function clearQrLogo() {
  $('qr-logo').value = '';
  setQrLogo(null, '', '');
}

function loadQrImage(file, label, onLoad) {
  if (!file) return;
  const png = file.type === 'image/png';
  const jpeg = file.type === 'image/jpeg';
  if (!png && !jpeg) {
    setQrError(`Choose a PNG or JPEG image for the ${label}.`);
    return false;
  }
  if (file.size > 2 * 1024 * 1024) {
    setQrError(`The ${label} must be 2 MB or smaller.`);
    return false;
  }
  const reader = new FileReader();
  reader.onload = () => onLoad(String(reader.result || ''), file);
  reader.onerror = () => setQrError('Could not read that image.');
  reader.readAsDataURL(file);
  return true;
}

function loadQrLogo(file) {
  if (!file) return;
  const accepted = loadQrImage(file, 'logo', (data) => {
    setQrLogo(data, file.name, `${(file.size / 1024).toFixed(1)} KB · uploaded`);
  });
  if (!accepted) $('qr-logo').value = '';
}

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Could not read the logo.'));
    reader.readAsDataURL(blob);
  });
}

async function loadBuiltinLogo(slug, label) {
  try {
    const response = await fetch(`/static/logos/${slug}.png`);
    if (!response.ok) throw new Error(`Could not load the ${label} logo.`);
    const data = await blobToDataUrl(await response.blob());
    setQrLogo(data, label, 'Built-in');
  } catch (error) {
    toast(error.message, 'error');
  }
}

function setQrLogoCat(category) {
  state.qrLogoCat = category;
  for (const button of document.querySelectorAll('[data-logo-cat]')) {
    if (!button.classList.contains('qr-logo-cat')) continue;
    const active = button.dataset.logoCat === category;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  for (const button of document.querySelectorAll('.qr-logo')) {
    button.hidden = button.dataset.logoCat !== category;
  }
}

function clearQrMaskImage() {
  state.qrMaskImage = null;
  state.qrMaskStats = null;
  $('qr-mask-image').value = '';
  $('qr-mask-image-clear').hidden = true;
  updateQrContrast();
  scheduleQrPreview(0);
}

function loadQrMaskImage(file) {
  if (!file) return;
  const accepted = loadQrImage(file, 'colour-mask image', (data) => {
    state.qrMaskImage = data;
    state.qrMaskStats = null;
    $('qr-mask-image-clear').hidden = false;
    analyseQrMask(data);
    scheduleQrPreview(0);
  });
  if (!accepted) $('qr-mask-image').value = '';
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand('copy');
    } finally {
      area.remove();
    }
  }
}

// --------------------------------------------------------------- QR scanner

const SCAN_HISTORY_KEY = 'thewholebit.scan-history.v1';
const SCAN_LIMIT = 30;

function scanKind(text) {
  if (/^https?:\/\//i.test(text)) return 'link';
  if (/^mailto:/i.test(text)) return 'email';
  if (/^tel:/i.test(text)) return 'phone';
  if (/^WIFI:/i.test(text)) return 'wifi';
  if (/^BEGIN:VCARD/i.test(text)) return 'contact';
  if (/^geo:/i.test(text)) return 'place';
  return 'text';
}

function scanId() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function loadScanHistory() {
  try {
    const raw = window.localStorage.getItem(SCAN_HISTORY_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) {
      state.scanHistory = [];
      return;
    }
    state.scanHistory = parsed
      .filter((entry) => entry && typeof entry.text === 'string' && entry.text.trim())
      .slice(0, SCAN_LIMIT)
      .map((entry) => ({
        id: typeof entry.id === 'string' ? entry.id : scanId(),
        text: entry.text,
        kind: typeof entry.kind === 'string' ? entry.kind : scanKind(entry.text),
        at: typeof entry.at === 'string' ? entry.at : new Date().toISOString(),
        source: typeof entry.source === 'string' ? entry.source : '',
      }));
  } catch {
    state.scanHistory = [];
  }
}

function saveScanHistory() {
  try {
    window.localStorage.setItem(
      SCAN_HISTORY_KEY,
      JSON.stringify(state.scanHistory.slice(0, SCAN_LIMIT))
    );
  } catch {
    /* Local storage can be full or disabled; the session still works. */
  }
}

function addScan(text, source) {
  const entry = {
    id: scanId(),
    text,
    kind: scanKind(text),
    at: new Date().toISOString(),
    source: source || '',
  };
  state.scanHistory = [
    entry,
    ...state.scanHistory.filter((item) => item.text !== text),
  ].slice(0, SCAN_LIMIT);
  saveScanHistory();
  renderScanResults();
}

function renderScanResults() {
  const history = state.scanHistory;
  const latest = history[0] || null;
  const older = history.slice(1);

  $('scan-count').textContent = String(history.length);
  $('scan-clear').hidden = history.length === 0;
  $('scan-latest').hidden = !latest;
  $('scan-empty').hidden = Boolean(latest);
  $('scan-history-title').hidden = older.length === 0;

  if (latest) {
    $('scan-latest-kind').textContent = latest.kind;
    $('scan-latest-text').textContent = latest.text;
    $('scan-latest-time').textContent =
      relativeTime(latest.at) + (latest.source ? ` · ${latest.source}` : '');
    $('scan-latest-time').title = fullDate(latest.at);

    const open = $('scan-open');
    const isLink = latest.kind === 'link';
    open.hidden = !isLink;
    if (isLink) open.href = latest.text;
    else open.removeAttribute('href');
  }

  const list = $('scan-history');
  list.replaceChildren();
  const fragment = document.createDocumentFragment();

  for (const entry of older) {
    const item = document.createElement('li');
    item.className = 'scan-item';

    const main = document.createElement('div');
    main.className = 'scan-item-main';

    const top = document.createElement('div');
    top.className = 'scan-item-top';
    const kind = document.createElement('span');
    kind.className = 'scan-kind';
    kind.textContent = entry.kind;
    const time = document.createElement('span');
    time.className = 'scan-time';
    time.textContent = relativeTime(entry.at);
    time.title = fullDate(entry.at);
    top.append(kind, time);

    const text = document.createElement('span');
    text.className = 'scan-item-text';
    text.textContent = entry.text;
    text.title = entry.text;

    main.append(top, text);

    const actions = document.createElement('div');
    actions.className = 'scan-item-actions';

    const copy = document.createElement('button');
    copy.className = 'icon-btn';
    copy.type = 'button';
    copy.textContent = '⧉';
    copy.title = 'Copy result';
    copy.setAttribute('aria-label', 'Copy scan result');
    copy.addEventListener('click', async () => {
      await copyText(entry.text);
      toast('Scan result copied', 'success');
    });

    const remove = document.createElement('button');
    remove.className = 'icon-btn danger';
    remove.type = 'button';
    remove.textContent = '✕';
    remove.title = 'Delete from history';
    remove.setAttribute('aria-label', 'Delete scan result');
    remove.addEventListener('click', () => {
      state.scanHistory = state.scanHistory.filter((item) => item.id !== entry.id);
      saveScanHistory();
      renderScanResults();
    });

    actions.append(copy, remove);
    item.append(main, actions);
    fragment.appendChild(item);
  }

  list.appendChild(fragment);
}

function setScanStatus(message, kind = 'info') {
  const status = $('scan-status');
  status.textContent = message || '';
  status.hidden = !message;
  status.className = `scan-status${kind === 'error' ? ' is-error' : ''}${
    kind === 'success' ? ' is-success' : ''
  }`;
}

function showScanPreview(file) {
  if (state.scanPreviewUrl) {
    URL.revokeObjectURL(state.scanPreviewUrl);
    state.scanPreviewUrl = null;
  }
  if (!file) {
    $('scan-preview').hidden = true;
    return;
  }
  state.scanPreviewUrl = URL.createObjectURL(file);
  $('scan-preview-image').src = state.scanPreviewUrl;
  $('scan-filename').textContent = file.name || 'Pasted image';
  $('scan-filesize').textContent = formatSize(file.size) || 'image';
  $('scan-preview').hidden = false;
}

function readScanImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => resolve({ image, url });
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('That image could not be opened.'));
    };
    image.src = url;
  });
}

function scanImageData(image, maxDimension) {
  const sourceWidth = image.naturalWidth || image.width;
  const sourceHeight = image.naturalHeight || image.height;
  if (!sourceWidth || !sourceHeight) throw new Error('That image has no pixels.');

  const longSide = Math.max(sourceWidth, sourceHeight);
  let scale = 1;
  if (longSide > maxDimension) scale = maxDimension / longSide;
  else if (longSide < 480) scale = Math.min(3, 480 / longSide);

  const width = Math.max(1, Math.round(sourceWidth * scale));
  const height = Math.max(1, Math.round(sourceHeight * scale));
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error('Canvas rendering is unavailable in this browser.');

  // A white base keeps transparent PNGs readable and matches how scanners
  // interpret quiet zones.
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, width, height);
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = 'high';
  context.drawImage(image, 0, 0, width, height);
  return context.getImageData(0, 0, width, height);
}

function contrastScanData(source) {
  const { data, width, height } = source;
  const pixels = width * height;
  const gray = new Uint8ClampedArray(pixels);
  const histogram = new Array(256).fill(0);

  for (let i = 0, p = 0; i < data.length; i += 4, p += 1) {
    const level = Math.round(0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]);
    gray[p] = level;
    histogram[level] += 1;
  }

  let sum = 0;
  for (let level = 0; level < 256; level += 1) sum += level * histogram[level];

  let sumBackground = 0;
  let weightBackground = 0;
  let best = 0;
  let threshold = 128;
  for (let level = 0; level < 256; level += 1) {
    weightBackground += histogram[level];
    if (!weightBackground) continue;
    const weightForeground = pixels - weightBackground;
    if (!weightForeground) break;
    sumBackground += level * histogram[level];
    const meanBackground = sumBackground / weightBackground;
    const meanForeground = (sum - sumBackground) / weightForeground;
    const between = weightBackground * weightForeground *
      (meanBackground - meanForeground) ** 2;
    if (between > best) {
      best = between;
      threshold = level;
    }
  }

  const output = new ImageData(width, height);
  for (let p = 0, i = 0; p < pixels; p += 1, i += 4) {
    const level = gray[p] <= threshold ? 0 : 255;
    output.data[i] = level;
    output.data[i + 1] = level;
    output.data[i + 2] = level;
    output.data[i + 3] = 255;
  }
  return output;
}

function decodeScanData(imageData) {
  if (typeof window.jsQR !== 'function') return null;
  try {
    const result = window.jsQR(imageData.data, imageData.width, imageData.height, {
      inversionAttempts: 'attemptBoth',
    });
    return result && typeof result.data === 'string' ? result.data : null;
  } catch {
    return null;
  }
}

async function decodeQrImage(file) {
  const { image, url } = await readScanImage(file);
  try {
    const decoded = new Set();
    for (const maxDimension of [1400, 2200]) {
      const base = scanImageData(image, maxDimension);
      const attempts = [base, contrastScanData(base)];
      for (const attempt of attempts) {
        if (decoded.size) break;
        const text = decodeScanData(attempt);
        if (text) decoded.add(text);
      }
      if (decoded.size) break;
    }
    return decoded.size ? [...decoded][0] : null;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function handleScanFile(file) {
  if (!file || state.scanBusy) return;
  if (!/^image\//i.test(file.type || '')) {
    setScanStatus('Choose an image file (PNG, JPEG, WebP or GIF).', 'error');
    return;
  }
  if (typeof window.jsQR !== 'function') {
    setScanStatus('The QR decoder did not load. Reload the page and try again.', 'error');
    return;
  }
  if (file.size > 15 * 1024 * 1024) {
    setScanStatus('That image is larger than 15 MB. Try a smaller one.', 'error');
    return;
  }

  state.scanBusy = true;
  const token = ++state.scanSeq;
  const button = $('scan-pick');
  button.disabled = true;
  button.textContent = 'Scanning…';
  showScanPreview(file);
  setScanStatus('Decoding image…');

  try {
    const text = await decodeQrImage(file);
    if (token !== state.scanSeq) return;
    if (!text) {
      setScanStatus(
        'No QR code found. Try a sharper, unrotated image with a clear quiet zone.',
        'error'
      );
      toast('No QR code found in that image', 'error');
      return;
    }
    addScan(text, file.name || 'Pasted image');
    const count = text.length;
    setScanStatus(`QR decoded · ${count} character${count === 1 ? '' : 's'}`, 'success');
    toast('QR code scanned', 'success');
  } catch (error) {
    if (token !== state.scanSeq) return;
    setScanStatus(error.message, 'error');
    toast(error.message, 'error');
  } finally {
    if (token === state.scanSeq) {
      state.scanBusy = false;
      button.disabled = false;
      button.textContent = 'Scan Image';
    }
  }
}

function handleScanFiles(files) {
  const list = Array.from(files || []);
  const file = list.find((item) => /^image\//i.test(item.type || ''));
  if (!file) {
    setScanStatus('That drop does not contain an image.', 'error');
    return;
  }
  handleScanFile(file);
}

async function clearScanHistory() {
  if (!state.scanHistory.length) return;
  if (!(await confirmAction('Delete all saved scan results?'))) return;
  state.scanHistory = [];
  saveScanHistory();
  renderScanResults();
  setScanStatus('');
  toast('Scan history cleared', 'success');
}

// ------------------------------------------------------------------- ZipIt

const ZIP_MAX_INPUT = 512 * 1024 * 1024;
const ZIP_TEXT_LIMIT = 256 * 1024;
const ZIP_IMAGE_TYPES = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  svg: 'image/svg+xml',
  bmp: 'image/bmp',
  avif: 'image/avif',
  ico: 'image/x-icon',
};
const ZIP_TEXT_EXTENSIONS = new Set([
  'txt', 'md', 'markdown', 'json', 'jsonl', 'csv', 'tsv', 'xml', 'yaml', 'yml',
  'toml', 'ini', 'cfg', 'conf', 'log', 'html', 'htm', 'css', 'scss', 'js', 'mjs',
  'cjs', 'jsx', 'ts', 'tsx', 'py', 'rb', 'php', 'java', 'c', 'h', 'cpp', 'hpp',
  'cs', 'go', 'rs', 'sh', 'bash', 'zsh', 'fish', 'sql', 'env', 'gitignore',
  'srt', 'vtt', 'tex', 'r', 'lua', 'swift', 'kt', 'dockerfile', 'makefile',
]);
const ZIP_AUDIO_EXTENSIONS = new Set(['mp3', 'wav', 'ogg', 'oga', 'm4a', 'aac', 'flac', 'opus']);
const ZIP_EXTENSION_BY_FORMAT = {
  zip: '.zip',
  tar: '.tar',
  'tar.gz': '.tar.gz',
  jar: '.jar',
  war: '.war',
  '7z': '.7z',
};
const ZIP_ZIP_FORMATS = new Set(['zip', 'jar', 'war']);
const ZIP_NAME_PATTERN = /\.(zip|tar\.gz|tgz|tar|gz|jar|war|7z)$/i;
const ZIP_TEXT_DECODER = new TextDecoder('utf-8', { fatal: false });
const ZIP_TEXT_ENCODER = new TextEncoder();

function zipBytes(value) {
  return formatSize(value) || '0 B';
}

function zipBaseName(path) {
  const parts = String(path || '').replace(/\/+$/, '').split('/');
  return parts[parts.length - 1] || String(path || '');
}

function zipDirName(path) {
  const parts = String(path || '').replace(/\/+$/, '').split('/');
  parts.pop();
  return parts.join('/');
}

function zipExtension(path) {
  const name = zipBaseName(path);
  const index = name.lastIndexOf('.');
  return index > 0 ? name.slice(index + 1).toLowerCase() : '';
}

function zipKind(path) {
  const extension = zipExtension(path);
  return extension ? extension.slice(0, 4).toUpperCase() : 'FILE';
}

function zipSanitizePath(value) {
  const parts = [];
  for (const raw of String(value || '').replace(/\\/g, '/').split('/')) {
    const part = raw.replace(/\0/g, '');
    if (!part || part === '.') continue;
    if (part === '..') {
      parts.pop();
      continue;
    }
    parts.push(part);
  }
  return parts.join('/');
}

function zipParentFolders(path) {
  const parts = String(path || '').split('/');
  const folders = [];
  for (let index = 1; index < parts.length; index += 1) {
    folders.push(parts.slice(0, index).join('/'));
  }
  return folders;
}

function zipSetStatus(id, message, kind = 'info') {
  const element = $(id);
  if (!element) return;
  element.textContent = message || '';
  element.hidden = !message;
  element.classList.toggle('is-success', kind === 'success');
  element.classList.toggle('is-error', kind === 'error');
}

function zipDownloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name || 'download';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function zipSetPane(pane) {
  const next = pane === 'extract' ? 'extract' : 'create';
  state.zip.pane = next;
  for (const button of document.querySelectorAll('[data-zip-pane]')) {
    const active = button.dataset.zipPane === next;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  $('zip-pane-create').hidden = next !== 'create';
  $('zip-pane-extract').hidden = next !== 'extract';
  if (next === 'extract') zipRenderArchive();
}

function zipFormatLabel(format) {
  const labels = {
    zip: 'ZIP',
    tar: 'TAR',
    'tar.gz': 'TAR.GZ',
    jar: 'JAR',
    war: 'WAR',
    '7z': '7Z',
    gzip: 'GZ',
  };
  return labels[format] || String(format || 'zip').toUpperCase();
}

function zipCreateFormat() {
  const value = $('zip-format').value;
  return ZIP_EXTENSION_BY_FORMAT[value] ? value : 'zip';
}

function zipEnsureName(name, format) {
  const extension = ZIP_EXTENSION_BY_FORMAT[format] || '.zip';
  let base = String(name || '')
    .trim()
    .replace(/[\\/:*?"<>|]/g, '-')
    .replace(/^\.+/, '');
  if (!base) base = 'archive';
  if (!base.toLowerCase().endsWith(extension)) {
    base = base.replace(ZIP_NAME_PATTERN, '') || 'archive';
    base += extension;
  }
  return base;
}

function zipSyncFormatControls() {
  const format = zipCreateFormat();
  const level = $('zip-level');
  if (format === 'tar') {
    if (!level.dataset.saved) level.dataset.saved = level.value;
    level.value = '0';
    level.disabled = true;
    $('zip-create-hint').textContent =
      'TAR is uncompressed. Everything is packed in your browser, and large archives can take a moment.';
  } else {
    if (level.dataset.saved) {
      level.value = level.dataset.saved;
      delete level.dataset.saved;
    }
    level.disabled = false;
    $('zip-create-hint').textContent =
      format === '7z'
        ? '7-Zip packs in your browser. Large archives can take a moment and use extra memory.'
        : 'Compression happens in your browser. Large archives can take a moment.';
  }
  $('zip-summary-format').textContent = zipFormatLabel(format);
}

function zipRenameForFormat() {
  const format = zipCreateFormat();
  const current = $('zip-name').value.trim() || 'archive.zip';
  const base = current.replace(ZIP_NAME_PATTERN, '') || 'archive';
  $('zip-name').value = `${base}${ZIP_EXTENSION_BY_FORMAT[format]}`;
  zipSyncFormatControls();
  zipRenderFiles();
}

function zipRenderFiles() {
  const files = state.zip.files.slice().sort((a, b) => a.path.localeCompare(b.path));
  state.zip.files = files;
  const folders = new Set();
  let total = 0;
  for (const file of files) {
    total += file.size;
    for (const folder of zipParentFolders(file.path)) folders.add(folder);
  }

  $('zip-file-count').textContent = String(files.length);
  $('zip-summary-files').textContent = String(files.length);
  $('zip-summary-size').textContent = zipBytes(total);
  $('zip-summary-folders').textContent = String(folders.size);
  $('zip-summary-format').textContent = zipFormatLabel($('zip-format').value);
  $('zip-file-empty').hidden = files.length > 0;
  $('zip-file-list').hidden = files.length === 0;
  $('zip-clear-files').hidden = files.length === 0;
  $('zip-create').disabled = files.length === 0 || state.zip.busy;

  const list = $('zip-file-list');
  list.replaceChildren();
  for (const file of files) {
    const item = document.createElement('li');
    item.className = 'zip-file-row';

    const kind = document.createElement('span');
    kind.className = 'zip-file-kind';
    kind.textContent = zipKind(file.path);

    const main = document.createElement('div');
    main.className = 'zip-file-main';
    const name = document.createElement('strong');
    name.textContent = zipBaseName(file.path);
    name.title = file.path;
    const path = document.createElement('span');
    path.className = 'zip-file-path';
    path.textContent = zipDirName(file.path) || 'root';
    main.append(name, path);

    const size = document.createElement('span');
    size.className = 'zip-file-size';
    size.textContent = zipBytes(file.size);

    const remove = document.createElement('button');
    remove.className = 'zip-file-remove';
    remove.type = 'button';
    remove.dataset.zipRemove = file.path;
    remove.setAttribute('aria-label', `Remove ${file.path}`);
    remove.textContent = '✕';

    item.append(kind, main, size, remove);
    list.append(item);
  }
}

function zipAddFiles(list, paths = null) {
  const files = Array.from(list || []);
  let added = 0;
  for (let index = 0; index < files.length; index += 1) {
    const file = files[index];
    const raw = (paths && paths[index]) || file.webkitRelativePath || file.name;
    const path = zipSanitizePath(raw);
    if (!path) continue;
    const entry = { path, size: file.size, file };
    const existing = state.zip.files.findIndex((item) => item.path === path);
    if (existing >= 0) state.zip.files[existing] = entry;
    else state.zip.files.push(entry);
    added += 1;
  }
  if (added) {
    $('zip-config-badge').textContent = 'ready';
    zipRenderFiles();
    zipSetStatus('zip-create-status', '');
  }
}

function zipClearFiles() {
  state.zip.files = [];
  $('zip-file-input').value = '';
  $('zip-folder-input').value = '';
  $('zip-config-badge').textContent = 'ready';
  zipSetStatus('zip-create-status', '');
  zipRenderFiles();
}

function zipReadDirectory(reader) {
  return new Promise((resolve, reject) => {
    const batches = [];
    const read = () => {
      reader.readEntries((entries) => {
        if (!entries.length) {
          resolve(batches.flat());
          return;
        }
        batches.push(...entries);
        read();
      }, reject);
    };
    read();
  });
}

async function zipWalkEntry(entry, prefix, output) {
  if (!entry) return;
  if (entry.isFile) {
    const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
    output.push({ file, path: `${prefix}${entry.name}` });
    return;
  }
  if (entry.isDirectory) {
    const nextPrefix = `${prefix}${entry.name}/`;
    const children = await zipReadDirectory(entry.createReader());
    for (const child of children) await zipWalkEntry(child, nextPrefix, output);
  }
}

async function zipCollectDrop(dataTransfer) {
  const output = [];
  const items = Array.from(dataTransfer?.items || []);
  const entries = items
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
    .filter(Boolean);
  if (entries.length) {
    for (const entry of entries) await zipWalkEntry(entry, '', output);
    if (output.length) return output;
  }
  for (const file of Array.from(dataTransfer?.files || [])) {
    output.push({ file, path: file.webkitRelativePath || file.name });
  }
  return output;
}

async function zipHandleCreateDrop(dataTransfer) {
  zipSetStatus('zip-create-status', 'Reading dropped files…');
  try {
    const entries = await zipCollectDrop(dataTransfer);
    if (!entries.length) throw new Error('That drop did not contain any files.');
    zipAddFiles(entries.map((item) => item.file), entries.map((item) => item.path));
    zipSetStatus('zip-create-status', '');
  } catch (error) {
    zipSetStatus('zip-create-status', error.message, 'error');
  }
}

function zipConcat(chunks) {
  const total = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const output = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    output.set(chunk, offset);
    offset += chunk.length;
  }
  return output;
}

function zipWriteText(target, offset, text, length) {
  const bytes = ZIP_TEXT_ENCODER.encode(String(text));
  target.set(bytes.subarray(0, length), offset);
}

function zipOctal(value, length) {
  const text = Math.max(0, Math.floor(Number(value) || 0)).toString(8);
  return `${text.padStart(length - 1, '0').slice(-(length - 1))}\0`;
}

function zipTarHeader(path, size, mtime, type) {
  const header = new Uint8Array(512);
  let name = String(path);
  let prefix = '';
  if (ZIP_TEXT_ENCODER.encode(name).length > 100) {
    const cut = name.lastIndexOf('/');
    if (cut > 0) {
      prefix = name.slice(0, cut);
      name = name.slice(cut + 1);
    }
    if (ZIP_TEXT_ENCODER.encode(prefix).length > 155) prefix = '';
    if (ZIP_TEXT_ENCODER.encode(name).length > 100) {
      name = ZIP_TEXT_DECODER.decode(ZIP_TEXT_ENCODER.encode(name).subarray(0, 100));
    }
  }

  zipWriteText(header, 0, name, 100);
  zipWriteText(header, 100, zipOctal(0o644, 8), 8);
  zipWriteText(header, 108, zipOctal(0, 8), 8);
  zipWriteText(header, 116, zipOctal(0, 8), 8);
  zipWriteText(header, 124, zipOctal(size, 12), 12);
  zipWriteText(header, 136, zipOctal(mtime, 12), 12);
  header.fill(0x20, 148, 156);
  header[156] = type.charCodeAt(0);
  zipWriteText(header, 257, 'ustar', 5);
  header[262] = 0;
  zipWriteText(header, 263, '00', 2);
  zipWriteText(header, 345, prefix, 155);

  let checksum = 0;
  for (const byte of header) checksum += byte;
  zipWriteText(header, 148, zipOctal(checksum, 7), 7);
  header[155] = 0x20;
  return header;
}

function zipBuildTar(items, folders, includeFolders, mtime) {
  const chunks = [];
  if (includeFolders) {
    for (const folder of [...folders].sort()) {
      chunks.push(zipTarHeader(`${folder}/`, 0, mtime, '5'));
    }
  }
  for (const item of items) {
    chunks.push(zipTarHeader(item.path, item.data.length, item.mtime || mtime, '0'));
    chunks.push(item.data);
    const padding = (512 - (item.data.length % 512)) % 512;
    if (padding) chunks.push(new Uint8Array(padding));
  }
  chunks.push(new Uint8Array(1024));
  return zipConcat(chunks);
}

function zipTarString(bytes, offset, length) {
  const slice = bytes.subarray(offset, offset + length);
  const end = slice.indexOf(0);
  return ZIP_TEXT_DECODER.decode(end >= 0 ? slice.subarray(0, end) : slice);
}

function zipTarOctal(bytes, offset, length) {
  const text = zipTarString(bytes, offset, length).trim().replace(/\s+/g, '');
  if (!text) return 0;
  const value = Number.parseInt(text, 8);
  return Number.isFinite(value) ? value : 0;
}

function zipLooksLikeTar(bytes) {
  if (!bytes || bytes.length < 512) return false;
  if (bytes.length >= 1024 && bytes.subarray(0, 1024).every((byte) => byte === 0)) return true;
  if (ZIP_TEXT_DECODER.decode(bytes.subarray(257, 262)) === 'ustar') return true;
  let checksum = 0;
  for (let index = 0; index < 512; index += 1) {
    checksum += index >= 148 && index < 156 ? 0x20 : bytes[index];
  }
  return checksum > 0 && checksum === zipTarOctal(bytes, 148, 8);
}

function zipTarPaxPath(data) {
  const text = ZIP_TEXT_DECODER.decode(data);
  let offset = 0;
  let path = '';
  while (offset < text.length) {
    const space = text.indexOf(' ', offset);
    if (space < 0) break;
    const length = Number.parseInt(text.slice(offset, space), 10);
    if (!Number.isFinite(length) || length <= 0) break;
    const record = text.slice(space + 1, offset + length - 1);
    const equals = record.indexOf('=');
    if (equals > 0 && record.slice(0, equals) === 'path') {
      path = record.slice(equals + 1);
    }
    offset += length;
  }
  return path;
}

function zipParseTar(input) {
  const entries = [];
  let offset = 0;
  let longName = '';
  let paxPath = '';
  while (offset + 512 <= input.length) {
    const header = input.subarray(offset, offset + 512);
    if (header.every((byte) => byte === 0)) break;
    const name = zipTarString(header, 0, 100);
    const prefix = zipTarString(header, 345, 155);
    const size = zipTarOctal(header, 124, 12);
    const mtime = zipTarOctal(header, 136, 12) * 1000;
    const type = String.fromCharCode(header[156] || 0x30);
    const start = offset + 512;
    const end = start + size;
    if (end > input.length) throw new Error('The TAR archive is truncated.');
    const data = input.subarray(start, end);
    if (type === 'L') {
      longName = ZIP_TEXT_DECODER.decode(data).replace(/\0.*$/s, '');
    } else if (type === 'x') {
      paxPath = zipTarPaxPath(data);
    } else if (type === 'g') {
      // Global PAX metadata does not affect the file browser.
    } else {
      const raw = paxPath || longName || (prefix ? `${prefix}/${name}` : name);
      longName = '';
      paxPath = '';
      const clean = zipSanitizePath(raw);
      if (clean) {
        entries.push({
          path: raw.endsWith('/') ? `${clean}/` : clean,
          data: type === '5' ? new Uint8Array(0) : data,
          directory: type === '5' || raw.endsWith('/'),
          mtime: mtime || null,
        });
      }
    }
    offset = start + Math.ceil(size / 512) * 512;
  }
  return entries;
}

let zip7zScriptPromise = null;
let zip7zEnginePromise = null;

function zipTempPath(prefix) {
  const token = Math.random().toString(36).slice(2, 8);
  return `/${prefix}-${Date.now()}-${token}`;
}

function zipLoadScript(src) {
  if (window.SevenZip) return Promise.resolve();
  if (!zip7zScriptPromise) {
    zip7zScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = src;
      script.async = true;
      script.onload = () => resolve();
      script.onerror = () => {
        zip7zScriptPromise = null;
        reject(new Error('The 7-Zip engine did not load. Reload the page and try again.'));
      };
      document.head.append(script);
    });
  }
  return zip7zScriptPromise;
}

async function zipEnsureSevenZip() {
  if (zip7zEnginePromise) return zip7zEnginePromise;
  zip7zEnginePromise = (async () => {
    await zipLoadScript('/static/vendor/7zz.umd.js');
    if (typeof window.SevenZip !== 'function') {
      throw new Error('The 7-Zip engine is unavailable in this browser.');
    }
    try {
      return await window.SevenZip({
        locateFile: (path) => `/static/vendor/${String(path).split('/').pop()}`,
        print: () => {},
        printErr: () => {},
      });
    } catch {
      throw new Error('The 7-Zip engine could not start in this browser.');
    }
  })();
  try {
    return await zip7zEnginePromise;
  } catch (error) {
    zip7zEnginePromise = null;
    throw error;
  }
}

function zipSevenZipLevel(level) {
  if (level <= 0) return 0;
  if (level <= 2) return 1;
  if (level <= 6) return 5;
  return 9;
}

function zipFsRemove(engine, path) {
  if (!path || path === '/') return;
  let stat;
  try {
    stat = engine.FS.stat(path);
  } catch {
    return;
  }
  if (engine.FS.isDir(stat.mode)) {
    for (const name of engine.FS.readdir(path)) {
      if (name === '.' || name === '..') continue;
      zipFsRemove(engine, `${String(path).replace(/\/+$/, '')}/${name}`);
    }
    try {
      engine.FS.rmdir(path);
    } catch {
      // The temporary folder is already gone.
    }
  } else {
    try {
      engine.FS.unlink(path);
    } catch {
      // The temporary file is already gone.
    }
  }
}

async function zipBuild7z(items, folders, includeFolders, level) {
  const engine = await zipEnsureSevenZip();
  const work = zipTempPath('zipit-work');
  const output = `${zipTempPath('zipit-out')}.7z`;
  let previous = '/';
  try {
    previous = engine.FS.cwd();
  } catch {
    // The engine starts at its root folder.
  }
  try {
    engine.FS.mkdirTree(work);
    if (includeFolders) {
      for (const folder of folders) engine.FS.mkdirTree(`${work}/${folder}`);
    }
    for (const item of items) {
      const target = `${work}/${item.path}`;
      const parent = target.slice(0, target.lastIndexOf('/'));
      if (parent) engine.FS.mkdirTree(parent);
      engine.FS.writeFile(target, item.data);
    }
    engine.FS.chdir(work);
    let code;
    try {
      const args = ['a', output, `-mx=${zipSevenZipLevel(level)}`, '-y', '-spd'];
      if (includeFolders) args.push('.');
      else for (const item of items) args.push(item.path);
      code = engine.callMain(args);
    } catch {
      zip7zEnginePromise = null;
      throw new Error('7-Zip could not create that archive.');
    } finally {
      try {
        engine.FS.chdir(previous);
      } catch {
        // The engine root is always available.
      }
    }
    if (code !== 0) {
      zip7zEnginePromise = null;
      throw new Error('7-Zip could not create that archive.');
    }
    return new Uint8Array(engine.FS.readFile(output));
  } finally {
    zipFsRemove(engine, work);
    zipFsRemove(engine, output);
  }
}

async function zipRead7z(bytes) {
  const engine = await zipEnsureSevenZip();
  const input = `${zipTempPath('zipit-read')}.7z`;
  const output = zipTempPath('zipit-extract');
  try {
    engine.FS.writeFile(input, bytes);
    engine.FS.mkdirTree(output);
    let code;
    try {
      code = engine.callMain(['x', input, `-o${output}`, '-y']);
    } catch {
      zip7zEnginePromise = null;
      throw new Error('That 7Z archive is encrypted or damaged and could not be opened.');
    }
    if (code !== 0) {
      zip7zEnginePromise = null;
      throw new Error('That 7Z archive is encrypted or damaged and could not be opened.');
    }
    const entries = [];
    const walk = (folder, prefix) => {
      for (const name of engine.FS.readdir(folder)) {
        if (name === '.' || name === '..') continue;
        const full = `${folder}/${name}`;
        const raw = `${prefix}${name}`;
        const clean = zipSanitizePath(raw);
        if (!clean) continue;
        const stat = engine.FS.stat(full);
        if (engine.FS.isDir(stat.mode)) {
          entries.push({
            path: `${clean}/`,
            data: new Uint8Array(0),
            directory: true,
            mtime: null,
          });
          walk(full, `${raw}/`);
        } else {
          entries.push({
            path: clean,
            data: new Uint8Array(engine.FS.readFile(full)),
            directory: false,
            mtime: null,
          });
        }
      }
    };
    walk(output, '');
    return entries;
  } finally {
    zipFsRemove(engine, input);
    zipFsRemove(engine, output);
  }
}

function zipDetectFormat(bytes, name) {
  if (!bytes || bytes.length < 4) {
    throw new Error('That file is empty or too small to be an archive.');
  }
  if (
    bytes[0] === 0x37 &&
    bytes[1] === 0x7a &&
    bytes[2] === 0xbc &&
    bytes[3] === 0xaf &&
    bytes[4] === 0x27 &&
    bytes[5] === 0x1c
  ) {
    return '7z';
  }
  if (bytes[0] === 0x50 && bytes[1] === 0x4b) {
    const lower = String(name || '').toLowerCase();
    if (lower.endsWith('.jar')) return 'jar';
    if (lower.endsWith('.war')) return 'war';
    return 'zip';
  }
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) return 'gzip';
  if (zipLooksLikeTar(bytes)) return 'tar';
  throw new Error(
    `${name || 'That file'} is not a supported archive (ZIP, TAR, TAR.GZ, GZ, JAR, WAR or 7Z).`
  );
}

async function zipCreateArchive() {
  if (state.zip.busy) return;
  if (!state.zip.files.length) {
    zipSetStatus('zip-create-status', 'Add at least one file first.', 'error');
    return;
  }
  const format = zipCreateFormat();
  const level = Math.min(9, Math.max(0, Number($('zip-level').value) || 0));
  const includeFolders = $('zip-keep-empty').checked;
  if (format === '7z') {
    zipSetStatus('zip-create-status', 'Loading the 7-Zip engine…');
  } else if (!window.fflate || typeof window.fflate.zipSync !== 'function') {
    zipSetStatus('zip-create-status', 'The archive engine did not load. Reload the page.', 'error');
    return;
  }
  const name = zipEnsureName($('zip-name').value, format);
  $('zip-name').value = name;
  const button = $('zip-create');
  state.zip.busy = true;
  button.disabled = true;
  button.textContent = 'Packing…';
  zipSetStatus('zip-create-status', 'Reading files…');

  try {
    await new Promise((resolve) => setTimeout(resolve, 30));
    const files = state.zip.files.slice().sort((a, b) => a.path.localeCompare(b.path));
    const folders = new Set();
    for (const file of files) {
      for (const folder of zipParentFolders(file.path)) folders.add(folder);
    }

    const items = [];
    for (const file of files) {
      zipSetStatus('zip-create-status', `Reading ${zipBaseName(file.path)}…`);
      const data = new Uint8Array(await file.file.arrayBuffer());
      if (file.file.lastModified) {
        items.push({ path: file.path, data, mtime: Math.floor(file.file.lastModified / 1000) });
      } else {
        items.push({ path: file.path, data });
      }
    }

    let output;
    if (ZIP_ZIP_FORMATS.has(format)) {
      const tree = Object.create(null);
      if (includeFolders) {
        for (const folder of folders) tree[`${folder}/`] = new Uint8Array(0);
      }
      for (const item of items) tree[item.path] = item.data;
      output = window.fflate.zipSync(tree, { level });
    } else if (format === '7z') {
      zipSetStatus('zip-create-status', 'Packing with 7-Zip…');
      output = await zipBuild7z(items, folders, includeFolders, level);
    } else {
      const mtime = Math.floor(Date.now() / 1000);
      const tar = zipBuildTar(items, folders, includeFolders, mtime);
      output = format === 'tar' ? tar : window.fflate.gzipSync(tar, { level });
    }

    const types = {
      zip: 'application/zip',
      jar: 'application/java-archive',
      war: 'application/zip',
      tar: 'application/x-tar',
      'tar.gz': 'application/gzip',
      '7z': 'application/x-7z-compressed',
    };
    const blob = new Blob([output], { type: types[format] || 'application/octet-stream' });
    zipDownloadBlob(blob, name);
    const original = items.reduce((sum, item) => sum + item.data.length, 0);
    const ratio = original > 0 ? Math.max(0, Math.round((1 - output.length / original) * 100)) : 0;
    zipSetStatus(
      'zip-create-status',
      `${name} · ${zipBytes(output.length)} · ${ratio}% smaller · downloaded`,
      'success'
    );
    $('zip-config-badge').textContent = 'done';
    toast('Archive created', 'success');
  } catch (error) {
    zipSetStatus('zip-create-status', error.message, 'error');
    toast(error.message, 'error');
  } finally {
    state.zip.busy = false;
    button.disabled = state.zip.files.length === 0;
    button.textContent = 'Create archive';
    zipRenderFiles();
  }
}

async function zipOpenArchive(file) {
  if (!file) return;
  if (state.zip.busy) return;
  if (file.size > ZIP_MAX_INPUT) {
    zipSetStatus('zip-open-status', 'That archive is larger than 512 MB.', 'error');
    return;
  }
  state.zip.busy = true;
  $('zip-open-badge').textContent = 'reading';
  zipSetStatus('zip-open-status', 'Opening archive…');
  const button = $('zip-open-pick');
  button.disabled = true;
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let format = zipDetectFormat(bytes, file.name);
    let items = [];
    let totalSize = 0;

    if (ZIP_ZIP_FORMATS.has(format)) {
      if (!window.fflate || typeof window.fflate.unzipSync !== 'function') {
        throw new Error('The ZIP engine did not load. Reload the page and try again.');
      }
      const unpacked = window.fflate.unzipSync(bytes);
      for (const [rawPath, data] of Object.entries(unpacked)) {
        const path = zipSanitizePath(rawPath);
        if (!path) continue;
        const directory = rawPath.endsWith('/');
        items.push({
          path: directory ? `${path}/` : path,
          data: directory ? new Uint8Array(0) : data,
          directory,
          mtime: null,
        });
        if (!directory) totalSize += data.length;
      }
    } else if (format === '7z') {
      items = await zipRead7z(bytes);
    } else if (format === 'gzip') {
      if (!window.fflate || typeof window.fflate.gunzipSync !== 'function') {
        throw new Error('The GZIP engine did not load. Reload the page and try again.');
      }
      const inflated = window.fflate.gunzipSync(bytes);
      if (zipLooksLikeTar(inflated)) {
        format = 'tar.gz';
        items = zipParseTar(inflated);
      } else {
        const name = zipBaseName(file.name).replace(/\.gz$/i, '') || 'extracted';
        items = [{ path: name, data: inflated, directory: false, mtime: null }];
      }
    } else {
      items = zipParseTar(bytes);
    }

    items.sort((a, b) => {
      if (a.directory !== b.directory) return a.directory ? -1 : 1;
      return a.path.localeCompare(b.path);
    });
    totalSize = items.reduce((sum, item) => sum + (item.directory ? 0 : item.data.length), 0);
    state.zip.archive = {
      name: file.name,
      size: file.size,
      format,
      entries: items,
      totalSize,
    };
    state.zip.selected = null;
    state.zip.filter = '';
    $('zip-search').value = '';
    zipSetStatus('zip-open-status', '');
    zipRenderArchive();
    toast(`Opened ${file.name}`, 'success');
  } catch (error) {
    state.zip.archive = null;
    state.zip.selected = null;
    zipRenderArchive();
    zipSetStatus('zip-open-status', error.message || 'Could not open that archive.', 'error');
    toast('Could not open archive', 'error');
  } finally {
    state.zip.busy = false;
    button.disabled = false;
  }
}

async function zipHandleOpenDrop(dataTransfer) {
  try {
    const entries = await zipCollectDrop(dataTransfer);
    if (!entries.length) throw new Error('That drop did not contain an archive.');
    await zipOpenArchive(entries[0].file);
  } catch (error) {
    zipSetStatus('zip-open-status', error.message, 'error');
  }
}

function zipArchiveFiles() {
  return state.zip.archive ? state.zip.archive.entries.filter((entry) => !entry.directory) : [];
}

function zipRenderArchive() {
  const archive = state.zip.archive;
  const hasArchive = Boolean(archive);
  $('zip-open-drop').hidden = hasArchive;
  $('zip-archive-summary').hidden = !hasArchive;
  $('zip-search').disabled = !hasArchive;
  $('zip-extract-all').disabled = !hasArchive || zipArchiveFiles().length === 0;
  $('zip-open-badge').textContent = hasArchive ? zipFormatLabel(archive.format) : 'none';
  $('zip-archive-files').textContent = hasArchive ? String(zipArchiveFiles().length) : '0';
  $('zip-entry-count').textContent = hasArchive ? String(zipArchiveFiles().length) : '0';
  $('zip-entry-empty').hidden = hasArchive;
  $('zip-entry-list').hidden = true;

  if (!hasArchive) {
    $('zip-open-badge').textContent = 'none';
    $('zip-archive-name').textContent = 'archive.zip';
    $('zip-archive-format').textContent = 'ZIP';
    $('zip-archive-size').textContent = '0 B';
    $('zip-archive-total').textContent = '0 B';
    $('zip-archive-ratio').textContent = '—';
    $('zip-entry-empty').querySelector('strong').textContent = 'No archive open';
    $('zip-entry-empty').querySelector('span').textContent =
      'Open an archive to browse and extract its contents.';
    state.zip.selected = null;
    zipClearPreview();
    return;
  }

  $('zip-archive-name').textContent = archive.name;
  $('zip-archive-format').textContent = zipFormatLabel(archive.format);
  $('zip-archive-size').textContent = zipBytes(archive.size);
  $('zip-archive-total').textContent = zipBytes(archive.totalSize);
  if (archive.totalSize > 0 && archive.size > 0) {
    const saved = Math.max(0, Math.round((1 - archive.size / archive.totalSize) * 100));
    $('zip-archive-ratio').textContent = `${saved}%`;
  } else {
    $('zip-archive-ratio').textContent = '—';
  }
  zipRenderEntries();
  if (state.zip.selected) {
    const selected = archive.entries.find((entry) => entry.path === state.zip.selected);
    if (selected) zipSelectEntry(selected.path);
    else zipClearPreview();
  } else {
    zipClearPreview();
  }
}

function zipRenderEntries() {
  const archive = state.zip.archive;
  const list = $('zip-entry-list');
  if (!archive) {
    $('zip-entry-list').hidden = true;
    $('zip-entry-empty').hidden = false;
    return;
  }
  const filter = state.zip.filter.trim().toLowerCase();
  const entries = archive.entries.filter(
    (entry) => !filter || entry.path.toLowerCase().includes(filter)
  );
  $('zip-entry-count').textContent = String(entries.length);
  $('zip-entry-empty').hidden = entries.length > 0;
  $('zip-entry-list').hidden = entries.length === 0;
  if (!entries.length) {
    const emptyArchive = archive.entries.length === 0;
    $('zip-entry-empty').querySelector('strong').textContent =
      emptyArchive ? 'Archive is empty' : 'No matching files';
    $('zip-entry-empty').querySelector('span').textContent = emptyArchive
      ? 'This archive does not contain any entries.'
      : 'Try a different filter to find an entry.';
  } else {
    $('zip-entry-empty').querySelector('strong').textContent = 'No archive open';
    $('zip-entry-empty').querySelector('span').textContent =
      'Open an archive to browse and extract its contents.';
  }

  list.replaceChildren();
  for (const entry of entries) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'zip-entry';
    if (entry.directory) button.classList.add('is-folder');
    if (entry.path === state.zip.selected) button.classList.add('is-active');
    button.dataset.zipPath = entry.path;

    const icon = document.createElement('span');
    icon.className = 'zip-entry-icon';
    icon.textContent = entry.directory ? 'DIR' : zipKind(entry.path);

    const main = document.createElement('span');
    main.className = 'zip-entry-main';
    const name = document.createElement('strong');
    name.textContent = zipBaseName(entry.path) || entry.path;
    name.title = entry.path;
    const path = document.createElement('span');
    path.className = 'zip-entry-path';
    path.textContent = zipDirName(entry.path) || 'root';
    main.append(name, path);

    const size = document.createElement('span');
    size.className = 'zip-entry-size';
    size.textContent = entry.directory ? '—' : zipBytes(entry.data.length);

    button.append(icon, main, size);
    item.append(button);
    list.append(item);
  }
}

function zipClearPreview() {
  if (state.zip.previewUrl) {
    URL.revokeObjectURL(state.zip.previewUrl);
    state.zip.previewUrl = null;
  }
  const image = $('zip-preview-image');
  if (image) {
    image.hidden = true;
    image.removeAttribute('src');
  }
  const text = $('zip-preview-text');
  if (text) {
    text.hidden = true;
    text.textContent = '';
  }
  const audio = $('zip-preview-audio');
  if (audio) {
    audio.hidden = true;
    audio.pause();
    audio.removeAttribute('src');
  }
  const glyph = $('zip-preview-glyph');
  if (glyph) glyph.hidden = true;
  $('zip-preview-content').hidden = true;
  $('zip-preview-empty').hidden = false;
  $('zip-preview-badge').textContent = '—';
  $('zip-preview-name').textContent = '';
  $('zip-preview-path').textContent = '';
  $('zip-preview-size').textContent = '—';
  $('zip-preview-type').textContent = '—';
  $('zip-preview-save').hidden = false;
  $('zip-preview-save').disabled = true;
}

function zipMimeFor(entry) {
  const extension = zipExtension(entry.path);
  if (ZIP_IMAGE_TYPES[extension]) return ZIP_IMAGE_TYPES[extension];
  if (ZIP_TEXT_EXTENSIONS.has(extension)) return 'text/plain';
  const audioTypes = {
    mp3: 'audio/mpeg',
    wav: 'audio/wav',
    ogg: 'audio/ogg',
    oga: 'audio/ogg',
    m4a: 'audio/mp4',
    aac: 'audio/aac',
    flac: 'audio/flac',
    opus: 'audio/opus',
  };
  return audioTypes[extension] || 'application/octet-stream';
}

function zipSelectEntry(path) {
  const archive = state.zip.archive;
  if (!archive) return;
  const entry = archive.entries.find((item) => item.path === path);
  if (!entry) {
    zipClearPreview();
    return;
  }
  state.zip.selected = entry.path;
  state.zip.previewUrl = null;
  for (const button of document.querySelectorAll('.zip-entry')) {
    button.classList.toggle('is-active', button.dataset.zipPath === entry.path);
  }

  zipClearPreview();
  state.zip.selected = entry.path;
  $('zip-preview-empty').hidden = true;
  $('zip-preview-content').hidden = false;
  $('zip-preview-name').textContent = zipBaseName(entry.path) || entry.path;
  $('zip-preview-path').textContent = entry.path;
  $('zip-preview-size').textContent = entry.directory ? '—' : zipBytes(entry.data.length);
  const mime = zipMimeFor(entry);
  const extension = zipExtension(entry.path);
  $('zip-preview-type').textContent = entry.directory
    ? 'Folder'
    : `${extension ? extension.toUpperCase() : 'File'} · ${mime}`;
  $('zip-preview-badge').textContent = entry.directory ? 'folder' : zipKind(entry.path);
  $('zip-preview-save').hidden = entry.directory;
  $('zip-preview-save').disabled = entry.directory;

  const image = $('zip-preview-image');
  const text = $('zip-preview-text');
  const audio = $('zip-preview-audio');
  const glyph = $('zip-preview-glyph');

  if (entry.directory) {
    glyph.hidden = false;
    glyph.textContent = 'DIR';
    return;
  }

  if (ZIP_IMAGE_TYPES[extension]) {
    const url = URL.createObjectURL(new Blob([entry.data], { type: mime }));
    state.zip.previewUrl = url;
    image.src = url;
    image.hidden = false;
    image.onerror = () => {
      image.hidden = true;
      glyph.hidden = false;
      glyph.textContent = zipKind(entry.path);
    };
    return;
  }

  if (ZIP_TEXT_EXTENSIONS.has(extension) && entry.data.length <= ZIP_TEXT_LIMIT) {
    text.textContent = ZIP_TEXT_DECODER.decode(entry.data);
    text.hidden = false;
    return;
  }

  if (ZIP_AUDIO_EXTENSIONS.has(extension)) {
    const url = URL.createObjectURL(new Blob([entry.data], { type: mime }));
    state.zip.previewUrl = url;
    audio.src = url;
    audio.hidden = false;
    audio.load();
    return;
  }

  glyph.hidden = false;
  glyph.textContent = zipKind(entry.path);
}

function zipPreviewSave() {
  const archive = state.zip.archive;
  if (!archive || !state.zip.selected) return;
  const entry = archive.entries.find((item) => item.path === state.zip.selected);
  if (!entry || entry.directory) return;
  zipDownloadBlob(new Blob([entry.data], { type: zipMimeFor(entry) }), zipBaseName(entry.path));
  toast('File downloaded', 'success');
}

function zipClearArchive() {
  state.zip.archive = null;
  state.zip.selected = null;
  state.zip.filter = '';
  $('zip-search').value = '';
  $('zip-open-input').value = '';
  zipSetStatus('zip-open-status', '');
  zipRenderArchive();
}

async function zipWriteEntry(root, entry) {
  const parts = zipSanitizePath(entry.path).split('/').filter(Boolean);
  if (!parts.length) return;
  if (entry.directory) {
    let directory = root;
    for (const part of parts) {
      directory = await directory.getDirectoryHandle(part, { create: true });
    }
    return;
  }
  const name = parts.pop();
  let directory = root;
  for (const part of parts) {
    directory = await directory.getDirectoryHandle(part, { create: true });
  }
  const handle = await directory.getFileHandle(name, { create: true });
  const writable = await handle.createWritable();
  await writable.write(entry.data);
  await writable.close();
}

async function zipExtractAll() {
  const archive = state.zip.archive;
  if (!archive) return;
  const files = zipArchiveFiles();
  const folders = archive.entries.filter((entry) => entry.directory);
  if (!files.length && !folders.length) return;

  if (typeof window.showDirectoryPicker === 'function') {
    let root;
    try {
      root = await window.showDirectoryPicker({ mode: 'readwrite' });
    } catch (error) {
      if (error && error.name === 'AbortError') return;
      zipSetStatus('zip-open-status', error.message || 'Could not open that folder.', 'error');
      return;
    }
    const button = $('zip-extract-all');
    button.disabled = true;
    button.textContent = 'Extracting…';
    try {
      let index = 0;
      for (const entry of archive.entries) {
        index += 1;
        zipSetStatus(
          'zip-open-status',
          `Extracting ${index} of ${archive.entries.length} · ${zipBaseName(entry.path) || entry.path}`
        );
        await zipWriteEntry(root, entry);
      }
      zipSetStatus(
        'zip-open-status',
        `Extracted ${files.length} file${files.length === 1 ? '' : 's'} to the selected folder.`,
        'success'
      );
      toast('Archive extracted', 'success');
    } catch (error) {
      zipSetStatus('zip-open-status', error.message || 'Extraction failed.', 'error');
      toast('Extraction failed', 'error');
    } finally {
      button.disabled = false;
      button.textContent = 'Extract all';
    }
    return;
  }

  const ok = await confirmAction(
    `This browser cannot write directly to a folder. Download ${files.length} file${
      files.length === 1 ? '' : 's'
    } individually?`,
    { title: 'ZipIt', confirmLabel: 'Download all' }
  );
  if (!ok) return;
  for (const entry of files) {
    zipDownloadBlob(new Blob([entry.data], { type: zipMimeFor(entry) }), zipBaseName(entry.path));
    await new Promise((resolve) => setTimeout(resolve, 220));
  }
  zipSetStatus('zip-open-status', `Downloaded ${files.length} extracted files.`, 'success');
  toast('Files extracted', 'success');
}

function zipBindDrop(zone, handler) {
  if (!zone) return;
  let depth = 0;
  zone.addEventListener('dragenter', (event) => {
    event.preventDefault();
    depth += 1;
    zone.classList.add('is-dragging');
  });
  zone.addEventListener('dragover', (event) => {
    event.preventDefault();
  });
  zone.addEventListener('dragleave', () => {
    depth = Math.max(0, depth - 1);
    if (!depth) zone.classList.remove('is-dragging');
  });
  zone.addEventListener('drop', (event) => {
    event.preventDefault();
    depth = 0;
    zone.classList.remove('is-dragging');
    handler(event.dataTransfer);
  });
}

// ------------------------------------------------------------ password vault

function vaultElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function loadVault() {
  try {
    applyVault(await api('/api/vault'));
  } catch (error) {
    toast(error.message, 'error');
  }
}

function applyVault(data) {
  if (!data || typeof data !== 'object') return;
  state.vault = {
    initialized: Boolean(data.initialized),
    unlocked: Boolean(data.unlocked),
    crypto: data.crypto !== false,
    recovery: Boolean(data.recovery),
    entries: Array.isArray(data.entries) ? data.entries : [],
  };
  if (!state.vault.unlocked) state.vaultGenerated = null;
  renderVault();
}

function renderVault() {
  const vault = state.vault;
  const locked = !vault.unlocked;
  $('vault-lock-panel').hidden = !locked;
  $('vault-generator-panel').hidden = locked;
  $('vault-list-panel').hidden = locked;

  if (locked) {
    const creating = !vault.initialized;
    const recovering = !creating && vault.recovery && state.vaultRecoveryOpen;
    $('vault-lock-title').textContent = creating ? 'Create your vault' : 'Unlock your vault';
    $('vault-lock-copy').textContent = creating
      ? 'Choose a master password. It encrypts every saved password on this device.'
      : vault.recovery
        ? 'Enter your master password, or use your recovery key if you forgot it.'
        : 'Enter your master password. This vault has no recovery key set up.';
    $('vault-master-confirm').hidden = !creating;
    $('vault-master-confirm-label').hidden = !creating;
    $('vault-master-confirm').required = creating;
    $('vault-master').autocomplete = creating ? 'new-password' : 'current-password';
    $('vault-auth-submit').textContent = creating ? 'Create vault' : 'Unlock vault';
    $('vault-auth-form').hidden = recovering;
    $('vault-recovery-form').hidden = !recovering;
    $('vault-recovery-toggle').hidden = creating || !vault.recovery || recovering;
    $('vault-crypto-warning').hidden = vault.crypto;
    $('vault-note').hidden = !vault.crypto;
    for (const field of $('vault-auth-form').querySelectorAll('input, button')) {
      field.disabled = !vault.crypto;
    }
    for (const field of $('vault-recovery-form').querySelectorAll('input, button')) {
      field.disabled = !vault.crypto;
    }
    $('vault-recovery-toggle').disabled = !vault.crypto;
    return;
  }

  $('vault-count').textContent = String(vault.entries.length);
  const hasEntries = vault.entries.length > 0;
  $('vault-empty').hidden = hasEntries;
  $('vault-entries').hidden = !hasEntries;
  $('vault-delete-all').disabled = !hasEntries;
  $('vault-recovery-setup').hidden = false;
  $('vault-recovery-setup').textContent =
    vault.recovery ? 'New recovery key' : 'Set up recovery';
  renderVaultEntries();
  renderVaultGenerated();
}

function renderVaultGenerated() {
  const result = state.vaultGenerated;
  const output = $('vault-result-password');
  output.textContent = result
    ? result.password
    : 'Click generate to create a password';
  output.classList.toggle('is-placeholder', !result);
  $('vault-strength-badge').textContent = result ? result.strength.label : '—';
  $('vault-copy-btn').disabled = !result;
  $('vault-save-btn').disabled = !result;
}

function renderVaultEntries() {
  const list = $('vault-entries');
  list.replaceChildren(
    ...state.vault.entries.map((entry) => vaultRow(entry))
  );
}

function vaultRow(entry) {
  const row = vaultElement('li', 'vault-entry');
  row.dataset.id = entry.id;

  const main = vaultElement('div', 'vault-entry-main');

  const head = vaultElement('div', 'vault-entry-head');
  head.append(
    vaultElement('strong', 'vault-entry-name', entry.username),
    vaultElement(
      'span',
      `vault-entry-strength strength-${entry.strength?.score || 0}`,
      entry.strength?.label || ''
    )
  );

  const secret = vaultElement('div', 'vault-entry-secret');
  const code = vaultElement('code', 'vault-entry-password', '•'.repeat(12));
  const reveal = vaultElement('button', 'btn ghost small', 'Show');
  reveal.type = 'button';
  reveal.setAttribute('aria-label', `Show password for ${entry.username}`);
  let visible = false;
  reveal.addEventListener('click', () => {
    visible = !visible;
    code.textContent = visible ? entry.password : '•'.repeat(12);
    reveal.textContent = visible ? 'Hide' : 'Show';
  });
  const copy = vaultElement('button', 'btn ghost small', 'Copy');
  copy.type = 'button';
  copy.setAttribute('aria-label', `Copy password for ${entry.username}`);
  copy.addEventListener('click', async () => {
    await copyText(entry.password);
    toast('Password copied', 'success');
  });
  secret.append(code, reveal, copy);

  const meta = vaultElement('div', 'vault-entry-meta');
  meta.append(
    vaultElement('span', '', `${entry.length} characters`),
    vaultElement('span', '', fullDate(entry.createdAt))
  );

  main.append(head, secret, meta);

  const remove = vaultElement('button', 'vault-entry-delete', '✕');
  remove.type = 'button';
  remove.title = 'Delete password';
  remove.setAttribute('aria-label', `Delete password for ${entry.username}`);
  remove.addEventListener('click', () => deleteVaultEntries([entry.id], entry.username));

  row.append(main, remove);
  return row;
}

async function vaultAuthSubmit(event) {
  event.preventDefault();
  if (state.vaultBusy) return;
  const creating = !state.vault.initialized;
  const master = $('vault-master').value;
  if (!master) {
    toast('Enter your master password.', 'error');
    return;
  }
  if (creating) {
    if (master.length < 8) {
      toast('Use a master password with at least 8 characters.', 'error');
      return;
    }
    if (master !== $('vault-master-confirm').value) {
      toast('The master passwords do not match.', 'error');
      return;
    }
  }
  state.vaultBusy = true;
  $('vault-auth-submit').disabled = true;
  try {
    const data = await api(creating ? '/api/vault/create' : '/api/vault/unlock', {
      method: 'POST',
      body: JSON.stringify({ master_password: master }),
    });
    $('vault-master').value = '';
    $('vault-master-confirm').value = '';
    state.vaultRecoveryOpen = false;
    applyVault(data);
    toast(creating ? 'Vault created' : 'Vault unlocked', 'success');
    if (creating) showRecoveryCode(data.recovery_code);
    else $('vault-label').focus();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.vaultBusy = false;
    $('vault-auth-submit').disabled = !state.vault.crypto;
  }
}

function showRecoveryCode(code) {
  if (!code) return;
  $('recovery-code').textContent = code;
  $('recovery-ack').checked = false;
  $('recovery-done').disabled = true;
  const dialog = $('recovery-dialog');
  if (typeof dialog.showModal === 'function') dialog.showModal();
  else dialog.setAttribute('open', '');
}

function vaultRecoveryToggle() {
  state.vaultRecoveryOpen = true;
  renderVault();
  $('vault-recovery-code').focus();
}

function vaultRecoveryCancel() {
  state.vaultRecoveryOpen = false;
  $('vault-recovery-code').value = '';
  $('vault-recovery-master').value = '';
  $('vault-recovery-confirm').value = '';
  renderVault();
}

async function vaultRecover(event) {
  event.preventDefault();
  if (state.vaultBusy) return;
  const code = $('vault-recovery-code').value.trim();
  const master = $('vault-recovery-master').value;
  const confirm = $('vault-recovery-confirm').value;
  if (!code) {
    toast('Enter your recovery key.', 'error');
    return;
  }
  if (master.length < 8) {
    toast('Use a new master password with at least 8 characters.', 'error');
    return;
  }
  if (master !== confirm) {
    toast('The new master passwords do not match.', 'error');
    return;
  }
  state.vaultBusy = true;
  $('vault-recovery-submit').disabled = true;
  try {
    const data = await api('/api/vault/recover', {
      method: 'POST',
      body: JSON.stringify({
        recovery_code: code,
        new_master_password: master,
      }),
    });
    state.vaultRecoveryOpen = false;
    $('vault-recovery-code').value = '';
    $('vault-recovery-master').value = '';
    $('vault-recovery-confirm').value = '';
    applyVault(data);
    showRecoveryCode(data.recovery_code);
    toast('Vault recovered with a new master password', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.vaultBusy = false;
    $('vault-recovery-submit').disabled = false;
  }
}

async function vaultSetupRecovery() {
  if (state.vaultBusy) return;
  if (state.vault.recovery) {
    const replace = await confirmAction(
      'Replace the current recovery key? The old key will stop working.',
      { title: 'TWB-Password Vault', confirmLabel: 'Replace key' }
    );
    if (!replace) return;
  }
  state.vaultBusy = true;
  $('vault-recovery-setup').disabled = true;
  try {
    const data = await api('/api/vault/recovery/setup', { method: 'POST' });
    applyVault(data);
    showRecoveryCode(data.recovery_code);
    toast('Recovery key created', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.vaultBusy = false;
    $('vault-recovery-setup').disabled = false;
  }
}

async function vaultGenerate() {
  if (state.vaultBusy) return;
  const sets = {
    upper: $('vault-upper').checked,
    lower: $('vault-lower').checked,
    digits: $('vault-digits').checked,
    symbols: $('vault-symbols').checked,
  };
  if (!Object.values(sets).some(Boolean)) {
    toast('Choose at least one character set.', 'error');
    return;
  }
  state.vaultBusy = true;
  $('vault-generate-btn').disabled = true;
  try {
    state.vaultGenerated = await api('/api/vault/generate', {
      method: 'POST',
      body: JSON.stringify({
        length: Number($('vault-length').value) || 16,
        ...sets,
      }),
    });
    renderVaultGenerated();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.vaultBusy = false;
    $('vault-generate-btn').disabled = false;
  }
}

async function vaultSave() {
  if (state.vaultBusy || !state.vaultGenerated) return;
  const username = $('vault-label').value.trim();
  if (!username) {
    toast('Add a username or label before saving.', 'error');
    $('vault-label').focus();
    return;
  }
  state.vaultBusy = true;
  $('vault-save-btn').disabled = true;
  try {
    const data = await api('/api/vault/entries', {
      method: 'POST',
      body: JSON.stringify({
        username,
        password: state.vaultGenerated.password,
      }),
    });
    applyVault(data);
    state.vaultGenerated = null;
    $('vault-label').value = '';
    renderVaultGenerated();
    toast('Saved to vault', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    state.vaultBusy = false;
    $('vault-save-btn').disabled = !state.vaultGenerated;
  }
}

async function deleteVaultEntries(ids, label = '') {
  if (!ids.length) return;
  const count = ids.length;
  const message = count === 1
    ? `Delete the password for “${label || 'this entry'}”?`
    : `Delete all ${count} saved passwords?`;
  if (!(await confirmAction(message, {
    title: 'TWB-Password Vault',
    confirmLabel: 'Delete',
  }))) return;
  try {
    const data = await api('/api/vault/delete', {
      method: 'POST',
      body: JSON.stringify({ ids }),
    });
    applyVault(data);
    toast(
      count === 1 ? 'Password deleted' : `${data.deleted || count} passwords deleted`,
      'success'
    );
  } catch (error) {
    toast(error.message, 'error');
  }
}

function vaultDeleteAll() {
  deleteVaultEntries(state.vault.entries.map((entry) => entry.id));
}

async function vaultLock() {
  try {
    state.vaultRecoveryOpen = false;
    applyVault(await api('/api/vault/lock', { method: 'POST' }));
    state.vaultGenerated = null;
    $('vault-master').value = '';
    $('vault-master-confirm').value = '';
    toast('Vault locked', 'success');
    renderVault();
  } catch (error) {
    toast(error.message, 'error');
  }
}

// ------------------------------------------------------------- rendering

function renderEmpty(title, text, actionLabel, illustration = null) {
  $('empty-title').textContent = title;
  $('empty-text').textContent = text;
  const art = $('empty-illustration');
  if (art) {
    art.hidden = !illustration;
    if (illustration) art.src = illustration;
  }
  const icon = $('empty-icon');
  if (icon) icon.hidden = Boolean(illustration);
  const action = $('empty-action');
  if (actionLabel) {
    action.textContent = actionLabel;
    action.hidden = false;
  } else {
    action.hidden = true;
  }
  $('empty-state').hidden = false;
  $('message-view').hidden = true;
}

function resetReader() {
  state.selectedId = null;
  state.selectedMessage = null;
  state.showImages = false;
  if (state.account) {
    renderEmpty(
      'Waiting for mail',
      'New messages appear here automatically.',
      null,
      '/static/icons/waiting-for-mail.png'
    );
  } else {
    renderEmpty(
      'No inbox yet',
      'Create a disposable address to start receiving mail.',
      'Create inbox',
      '/static/icons/empty-inbox.png'
    );
  }
}

function renderAccountBar() {
  const bar = $('account-bar');
  const actions = $('account-actions');
  if (!state.account) {
    bar.hidden = true;
    actions.hidden = true;
    $('account-empty').hidden = false;
    $('message-count').textContent = '0';
    $('list-status').hidden = false;
    $('list-status').textContent = 'No inbox yet';
    $('message-list').replaceChildren();
    $('message-list').hidden = true;
    $('refresh-btn').disabled = true;
    $('delete-inbox-btn').disabled = true;
    return;
  }

  bar.hidden = false;
  actions.hidden = false;
  $('account-empty').hidden = true;
  $('address-text').textContent = state.account.address;
  $('refresh-btn').disabled = false;
  $('delete-inbox-btn').disabled = false;

  const select = $('account-select');
  select.replaceChildren(
    ...state.accounts.map((account) => new Option(account.address, account.address))
  );
  select.value = state.account.address;
  $('message-list').hidden = false;
}

function renderMessages() {
  hideMessageMenu();
  const list = $('message-list');
  $('message-count').textContent = String(state.total);
  list.replaceChildren();

  if (!state.messages.length) {
    list.hidden = true;
    $('list-status').hidden = false;
    $('list-status').textContent = 'Inbox is empty';
    return;
  }

  $('list-status').hidden = true;
  list.hidden = false;
  const fragment = document.createDocumentFragment();

  for (const message of state.messages) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `message-row${message.seen ? '' : ' unread'}`;
    if (message.id === state.selectedId) button.classList.add('selected');
    button.dataset.id = message.id;

    const dot = document.createElement('span');
    dot.className = 'dot';

    const main = document.createElement('span');
    main.className = 'row-main';

    const top = document.createElement('span');
    top.className = 'row-top';
    const sender = document.createElement('span');
    sender.className = 'sender';
    sender.textContent = message.from?.name || message.from?.address || 'Unknown sender';
    const time = document.createElement('span');
    time.className = 'row-time';
    time.textContent = relativeTime(message.createdAt);
    time.title = fullDate(message.createdAt);
    top.append(sender, time);

    const subject = document.createElement('span');
    subject.className = 'row-subject';
    subject.textContent = message.subject || '(no subject)';

    const intro = document.createElement('span');
    intro.className = 'row-intro';
    intro.textContent = message.intro || '';

    main.append(top, subject, intro);
    button.append(dot, main);
    item.appendChild(button);
    fragment.appendChild(item);
  }

  list.appendChild(fragment);
}

function buildEmailDocument(html, loadImages) {
  const parsed = new DOMParser().parseFromString(html, 'text/html');

  parsed
    .querySelectorAll('script, iframe, object, embed, link, meta, base, form, input, button, textarea, select')
    .forEach((element) => element.remove());

  for (const element of parsed.querySelectorAll('*')) {
    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase();
      const value = attribute.value || '';
      const compact = value.replace(/[\u0000-\u0020]/g, '').toLowerCase();

      if (name.startsWith('on') || name === 'srcdoc' || name === 'formaction') {
        element.removeAttribute(attribute.name);
        continue;
      }
      if (name === 'srcset') {
        element.removeAttribute(attribute.name);
        continue;
      }
      if ((name === 'href' || name === 'src' || name === 'xlink:href') &&
          compact.startsWith('javascript:')) {
        element.removeAttribute(attribute.name);
        continue;
      }
      if (name === 'href' && !/^(https?:|mailto:|tel:|#|\/)/.test(compact)) {
        element.removeAttribute(attribute.name);
      }
    }

    if (element.tagName === 'A') {
      element.setAttribute('target', '_blank');
      element.setAttribute('rel', 'noopener noreferrer');
    }

    if (element.tagName === 'IMG' && !loadImages) {
      const source = element.getAttribute('src');
      if (source) {
        element.setAttribute('data-original-src', source);
      }
      element.setAttribute('src', TRANSPARENT_PIXEL);
      element.setAttribute('data-images-blocked', '1');
      element.removeAttribute('srcset');
    }

    if (!loadImages) {
      element.removeAttribute('background');
      const inlineStyle = element.getAttribute('style');
      if (inlineStyle && /url\s*\(/i.test(inlineStyle)) {
        element.setAttribute('style', inlineStyle.replace(/url\s*\([^)]*\)/gi, 'none'));
      }
    }
  }

  if (!loadImages) {
    for (const styleTag of parsed.querySelectorAll('style')) {
      if (/url\s*\(|@import/i.test(styleTag.textContent || '')) styleTag.remove();
    }
  }

  const style = `
    :root { color-scheme: light; }
    html, body { margin: 0; padding: 0; }
    body {
      font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
      color: #1b2430; background: #fff; padding: 18px; line-height: 1.55;
      font-size: 14.5px; overflow-wrap: anywhere;
    }
    img { max-width: 100%; height: auto; }
    a { color: #0b63c5; }
    table { max-width: 100% !important; }
    pre { white-space: pre-wrap; }
    [data-images-blocked="1"] {
      min-width: 14px; min-height: 14px; opacity: .25;
      outline: 1px dashed #c9d3df; outline-offset: 2px;
    }
  `;

  const body = parsed.body ? parsed.body.innerHTML : '';
  return (
    '<!doctype html><html><head><meta charset="utf-8">' +
    '<base target="_blank">' +
    `<style>${style}</style></head><body>${body}</body></html>`
  );
}

function addMeta(label, value) {
  const term = document.createElement('dt');
  term.textContent = label;
  const detail = document.createElement('dd');
  detail.textContent = value || '—';
  $('msg-meta').append(term, detail);
}

function renderMessage(message) {
  state.selectedMessage = message;
  $('empty-state').hidden = true;
  $('message-view').hidden = false;

  $('msg-subject').textContent = message.subject || '(no subject)';
  const sender = message.from || {};
  $('msg-sender').textContent = sender.name
    ? `${sender.name} <${sender.address || ''}>`
    : sender.address || 'Unknown sender';

  const meta = $('msg-meta');
  meta.replaceChildren();
  addMeta('From', sender.address || '');
  addMeta(
    'To',
    (message.to || []).map((entry) => entry.address).filter(Boolean).join(', ')
  );
  addMeta('Date', fullDate(message.createdAt));
  const size = formatSize(message.size);
  if (size) addMeta('Size', size);

  const body = $('body-wrap');
  body.replaceChildren();
  const hasHtml = typeof message.html === 'string' && message.html.trim() !== '';

  if (hasHtml) {
    const frame = document.createElement('iframe');
    frame.className = 'email-frame';
    frame.title = 'Message body';
    frame.setAttribute('sandbox', 'allow-popups allow-popups-to-escape-sandbox');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    frame.srcdoc = buildEmailDocument(message.html, state.showImages);
    body.appendChild(frame);
  } else {
    const pre = document.createElement('pre');
    pre.className = 'text-body';
    pre.textContent = message.text || '(This message has no content.)';
    body.appendChild(pre);
  }

  const toggle = $('toggle-images');
  const hasImages = /<img\b/i.test(message.html || '');
  toggle.hidden = !hasImages;
  toggle.textContent = state.showImages ? 'Hide images' : 'Load images';

  const attachments = message.attachments || [];
  const attachmentWrap = $('attachments');
  const attachmentList = $('attachment-list');
  attachmentList.replaceChildren();
  if (attachments.length) {
    attachmentWrap.hidden = false;
    for (const attachment of attachments) {
      const link = document.createElement('a');
      link.className = 'attachment';
      link.href = `/api/messages/${encodeURIComponent(message.id)}/attachment/${encodeURIComponent(attachment.id)}`;
      link.setAttribute('download', attachment.filename || 'attachment');

      const icon = document.createElement('span');
      icon.textContent = '📎';
      icon.setAttribute('aria-hidden', 'true');
      const name = document.createElement('span');
      name.textContent = attachment.filename || 'attachment';
      const sizeLabel = document.createElement('span');
      sizeLabel.className = 'size';
      sizeLabel.textContent = formatSize(attachment.size);

      link.append(icon, name);
      if (sizeLabel.textContent) link.append(sizeLabel);
      attachmentList.appendChild(link);
    }
  } else {
    attachmentWrap.hidden = true;
  }
}

// ------------------------------------------------------------------ actions

async function openMessage(id) {
  try {
    const message = await api(`/api/messages/${encodeURIComponent(id)}`);
    state.selectedId = id;
    state.showImages = false;
    renderMessage(message);

    const summary = state.messages.find((item) => item.id === id);
    if (summary) summary.seen = true;
    renderMessages();

    if (window.matchMedia('(max-width: 900px)').matches) {
      $('reader').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function loadMessages({ silent = false } = {}) {
  if (!state.account || state.loading) return;
  state.loading = true;
  if (!silent) setStatus('Refreshing…');
  try {
    const data = await api('/api/messages?page=1');
    const alreadySeen = new Set(state.messages.filter((item) => item.seen).map((item) => item.id));
    state.messages = (data.items || []).map((item) => (
      item.seen || alreadySeen.has(item.id) ? { ...item, seen: true } : item
    ));
    state.total = data.total || 0;
    renderMessages();
    if (!state.selectedId) {
      if (state.messages.length) {
        renderEmpty('Select a message', 'Choose an email from the inbox to read it.', null);
      } else {
        renderEmpty(
          'Waiting for mail',
          'New messages appear here automatically.',
          null,
          '/static/icons/waiting-for-mail.png'
        );
      }
    }
    setStatus('Refreshes every 10s');
  } catch (error) {
    setStatus(`Refresh failed: ${error.message}`);
    if (!silent) toast(error.message, 'error');
  } finally {
    state.loading = false;
  }
}

function applyState(data) {
  state.account = data.account || null;
  state.accounts = data.accounts || [];
  renderProviderOptions(data.providers);
  state.qr = data.qr || {
    available: true,
    png: true,
    jpeg: true,
    logo: true,
    module_drawers: [],
    color_masks: [],
    svg_drawers: [],
    patterns: [],
    shapes: [],
    eyes: [],
    frames: [],
  };
  renderAccountBar();
  updateFooterVisibility();
  applyQrAvailability();
  updateQrStyleRows();
}

function openNewDialog() {
  $('new-form').reset();
  $('new-dialog').showModal();
  $('new-provider').focus();
}

async function createInbox(event) {
  event.preventDefault();
  const provider = $('new-provider').value;
  const button = $('create-new');
  button.disabled = true;
  button.textContent = 'Creating…';
  try {
    const data = await api('/api/accounts', {
      method: 'POST',
      body: JSON.stringify({ provider }),
    });
    applyState(data);
    $('new-dialog').close();
    state.selectedId = null;
    state.selectedMessage = null;
    resetReader();
    await loadMessages();
    toast('Inbox created', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    button.disabled = false;
    button.textContent = 'Create inbox';
  }
}

async function deleteMessage(id) {
  if (!id) return;
  if (!(await confirmAction('Delete this email permanently?'))) return;
  hideMessageMenu();
  try {
    await api(`/api/messages/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (state.selectedId === id) {
      state.selectedId = null;
      state.selectedMessage = null;
      resetReader();
    }
    await loadMessages();
    toast('Email deleted', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function deleteSelectedMessage() {
  if (state.selectedId) await deleteMessage(state.selectedId);
}

async function deleteCurrentInbox() {
  if (!state.account) return;
  const address = state.account.address;
  if (!(await confirmAction(`Delete ${address} and stop receiving mail for it?`))) return;

  const button = $('delete-inbox-btn');
  button.disabled = true;
  try {
    const data = await api('/api/accounts/delete', {
      method: 'POST',
      body: JSON.stringify({ address, remote: true }),
    });
    applyState(data);
    state.messages = [];
    state.total = 0;
    state.selectedId = null;
    state.selectedMessage = null;
    resetReader();
    renderMessages();
    if (state.account) await loadMessages();
    toast('Inbox deleted', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    button.disabled = !state.account;
  }
}

// -------------------------------------------------------------------- setup

function bindUI() {
  $('copy-address').addEventListener('click', async () => {
    if (!state.account) return;
    await copyText(state.account.address);
    toast('Address copied', 'success');
  });

  $('new-inbox-btn').addEventListener('click', openNewDialog);
  $('delete-inbox-btn').addEventListener('click', deleteCurrentInbox);
  $('empty-action').addEventListener('click', () => {
    if (state.account) loadMessages();
    else openNewDialog();
  });
  $('refresh-btn').addEventListener('click', () => loadMessages());

  for (const tab of document.querySelectorAll('[data-view]')) {
    tab.addEventListener('click', () => switchView(tab.dataset.view));
  }
  $('theme-toggle').addEventListener('click', toggleTheme);

  for (const button of document.querySelectorAll('[data-qr-pane]')) {
    button.addEventListener('click', () => setQrPane(button.dataset.qrPane));
  }

  $('qr-form').addEventListener('submit', (event) => {
    event.preventDefault();
    renderQrPreview();
  });

  $('vault-auth-form').addEventListener('submit', vaultAuthSubmit);
  $('vault-recovery-form').addEventListener('submit', vaultRecover);
  $('vault-recovery-toggle').addEventListener('click', vaultRecoveryToggle);
  $('vault-recovery-cancel').addEventListener('click', vaultRecoveryCancel);
  $('vault-recovery-setup').addEventListener('click', vaultSetupRecovery);
  $('vault-length').addEventListener('input', () => {
    $('vault-length-value').textContent = $('vault-length').value;
  });
  $('vault-generate-btn').addEventListener('click', vaultGenerate);
  $('vault-save-btn').addEventListener('click', vaultSave);
  $('vault-copy-btn').addEventListener('click', async () => {
    if (!state.vaultGenerated) return;
    await copyText(state.vaultGenerated.password);
    toast('Password copied', 'success');
  });
  $('vault-lock-btn').addEventListener('click', vaultLock);
  $('vault-delete-all').addEventListener('click', vaultDeleteAll);
  $('vault-label').addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    if (state.vaultGenerated) vaultSave();
    else vaultGenerate();
  });
  $('recovery-copy').addEventListener('click', async () => {
    await copyText($('recovery-code').textContent);
    toast('Recovery key copied', 'success');
  });
  $('recovery-ack').addEventListener('change', (event) => {
    $('recovery-done').disabled = !event.target.checked;
  });

  for (const button of document.querySelectorAll('.qr-content-tab[data-qr-content]')) {
    button.addEventListener('click', () => setQrContent(button.dataset.qrContent));
  }
  $('qr-more-btn').addEventListener('click', openQrMore);
  $('qr-more-close').addEventListener('click', closeQrMore);
  $('qr-more-dialog').addEventListener('click', (event) => {
    if (event.target === $('qr-more-dialog')) closeQrMore();
  });
  $('qr-more-grid').addEventListener('click', (event) => {
    const card = event.target.closest('[data-qr-content]');
    if (!card) return;
    setQrContent(card.dataset.qrContent);
    closeQrMore();
  });

  for (const button of document.querySelectorAll('[data-qr-design]')) {
    button.addEventListener('click', () => setQrDesign(button.dataset.qrDesign));
  }

  for (const [selector, attribute, key] of [
    ['[data-qr-pattern]', 'qrPattern', 'qrPattern'],
    ['[data-qr-eye]', 'qrEye', 'qrEyes'],
    ['[data-qr-frame]', 'qrFrame', 'qrFrame'],
  ]) {
    for (const button of document.querySelectorAll(selector)) {
      button.addEventListener('click', () => {
        state[key] = button.dataset[attribute];
        for (const other of document.querySelectorAll(selector)) {
          const active = other === button;
          other.classList.toggle('is-active', active);
          other.setAttribute('aria-pressed', active ? 'true' : 'false');
        }
        $('qr-frame-label-row').hidden = state.qrFrame !== 'label';
        scheduleQrPreview(0);
      });
    }
  }

  for (const button of document.querySelectorAll('.qr-logo-cat[data-logo-cat]')) {
    button.addEventListener('click', () => setQrLogoCat(button.dataset.logoCat));
  }
  $('qr-logo-grid').addEventListener('click', (event) => {
    const logo = event.target.closest('.qr-logo');
    if (!logo) return;
    loadBuiltinLogo(logo.dataset.logo, logo.dataset.logoLabel || logo.dataset.logo);
  });

  for (const control of document.querySelectorAll('#qr-form input, #qr-form textarea')) {
    control.addEventListener('input', () => scheduleQrPreview());
  }
  for (const [input, label] of [
    [$('qr-fill'), $('qr-fill-value')],
    [$('qr-accent'), $('qr-accent-value')],
    [$('qr-back'), $('qr-back-value')],
  ]) {
    input.addEventListener('input', () => {
      label.textContent = input.value;
      updateQrContrast();
    });
  }
  for (const control of [$('qr-ec'), $('qr-mask'), $('qr-wifi-security')]) {
    control.addEventListener('change', () => {
      if (control.id === 'qr-mask') {
        updateQrStyleRows();
        updateQrContrast();
      }
      scheduleQrPreview(0);
    });
  }

  $('qr-format').addEventListener('change', () => {
    $('qr-download').dataset.qrDownload = $('qr-format').value;
  });
  $('qr-download').addEventListener('click', () => downloadQr($('qr-format').value));

  $('qr-logo').addEventListener('change', (event) => loadQrLogo(event.target.files[0]));
  $('qr-logo-clear').addEventListener('click', clearQrLogo);
  $('qr-mask-image').addEventListener('change', (event) => loadQrMaskImage(event.target.files[0]));
  $('qr-mask-image-clear').addEventListener('click', clearQrMaskImage);

  $('scan-pick').addEventListener('click', () => $('scan-file').click());
  $('scan-file').addEventListener('change', (event) => {
    handleScanFiles(event.target.files);
    event.target.value = '';
  });
  $('scan-clear').addEventListener('click', clearScanHistory);
  $('scan-copy').addEventListener('click', async () => {
    const latest = state.scanHistory[0];
    if (!latest) return;
    await copyText(latest.text);
    toast('Scan result copied', 'success');
  });

  for (const button of document.querySelectorAll('[data-zip-pane]')) {
    button.addEventListener('click', () => zipSetPane(button.dataset.zipPane));
  }
  $('zip-add-files').addEventListener('click', () => $('zip-file-input').click());
  $('zip-add-folder').addEventListener('click', () => $('zip-folder-input').click());
  $('zip-file-input').addEventListener('change', (event) => {
    zipAddFiles(event.target.files);
    event.target.value = '';
  });
  $('zip-folder-input').addEventListener('change', (event) => {
    zipAddFiles(event.target.files);
    event.target.value = '';
  });
  $('zip-clear-files').addEventListener('click', zipClearFiles);
  $('zip-file-list').addEventListener('click', (event) => {
    const remove = event.target.closest('[data-zip-remove]');
    if (!remove) return;
    state.zip.files = state.zip.files.filter((file) => file.path !== remove.dataset.zipRemove);
    zipRenderFiles();
  });
  $('zip-format').addEventListener('change', zipRenameForFormat);
  $('zip-level').addEventListener('change', zipRenderFiles);
  $('zip-create').addEventListener('click', zipCreateArchive);
  $('zip-name').addEventListener('input', () => {
    $('zip-config-badge').textContent = 'ready';
  });

  $('zip-open-pick').addEventListener('click', () => $('zip-open-input').click());
  $('zip-open-input').addEventListener('change', (event) => {
    const file = event.target.files && event.target.files[0];
    if (file) zipOpenArchive(file);
    event.target.value = '';
  });
  $('zip-open-clear').addEventListener('click', zipClearArchive);
  $('zip-search').addEventListener('input', () => {
    state.zip.filter = $('zip-search').value;
    zipRenderEntries();
  });
  $('zip-extract-all').addEventListener('click', zipExtractAll);
  $('zip-entry-list').addEventListener('click', (event) => {
    const button = event.target.closest('[data-zip-path]');
    if (button) zipSelectEntry(button.dataset.zipPath);
  });
  $('zip-preview-save').addEventListener('click', zipPreviewSave);
  zipBindDrop($('zip-drop'), zipHandleCreateDrop);
  zipBindDrop($('zip-open-drop'), zipHandleOpenDrop);

  document.addEventListener('paste', (event) => {
    if (state.view !== 'zip') return;
    const files = Array.from(event.clipboardData?.files || []);
    if (!files.length) return;
    event.preventDefault();
    if (state.zip.pane === 'extract') zipOpenArchive(files[0]);
    else zipAddFiles(files);
  });

  const dropZone = $('scan-drop');
  let dragDepth = 0;
  dropZone.addEventListener('dragenter', (event) => {
    event.preventDefault();
    dragDepth += 1;
    dropZone.classList.add('is-dragging');
  });
  dropZone.addEventListener('dragover', (event) => {
    event.preventDefault();
  });
  dropZone.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) dropZone.classList.remove('is-dragging');
  });
  dropZone.addEventListener('drop', (event) => {
    event.preventDefault();
    dragDepth = 0;
    dropZone.classList.remove('is-dragging');
    handleScanFiles(event.dataTransfer?.files);
  });

  document.addEventListener('paste', (event) => {
    if (state.view !== 'qr' || state.qrPane !== 'scanner') return;
    const items = Array.from(event.clipboardData?.items || []);
    const imageItem = items.find((item) => /^image\//i.test(item.type || ''));
    if (!imageItem) return;
    const file = imageItem.getAsFile();
    if (!file) return;
    event.preventDefault();
    const named = file.name
      ? file
      : new File([file], 'pasted-image.png', { type: file.type || 'image/png' });
    handleScanFile(named);
  });

  window.addEventListener('hashchange', () => {
    switchView(window.location.hash.slice(1) || 'home');
  });

  $('new-form').addEventListener('submit', createInbox);
  $('cancel-new').addEventListener('click', () => $('new-dialog').close());
  $('new-dialog').addEventListener('click', (event) => {
    if (event.target === $('new-dialog')) $('new-dialog').close();
  });

  $('message-list').addEventListener('click', (event) => {
    hideMessageMenu();
    const row = event.target.closest('.message-row');
    if (row && row.dataset.id) openMessage(row.dataset.id);
  });

  $('message-list').addEventListener('contextmenu', (event) => {
    const row = event.target.closest('.message-row');
    if (!row || !row.dataset.id) return;
    event.preventDefault();
    showMessageMenu(event, row.dataset.id);
  });

  $('message-menu').addEventListener('click', (event) => {
    const action = event.target.closest('[data-menu-action]');
    if (!action) return;
    const id = state.messageMenuId;
    if (action.dataset.menuAction === 'open') {
      hideMessageMenu();
      if (id) openMessage(id);
    } else if (action.dataset.menuAction === 'delete') {
      deleteMessage(id);
    }
  });

  document.addEventListener('click', (event) => {
    if (!event.target.closest('#message-menu')) hideMessageMenu();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') hideMessageMenu();
  });
  window.addEventListener('blur', hideMessageMenu);
  window.addEventListener('resize', hideMessageMenu);
  document.addEventListener('scroll', hideMessageMenu, true);

  $('delete-btn').addEventListener('click', deleteSelectedMessage);

  $('toggle-images').addEventListener('click', () => {
    if (!state.selectedMessage) return;
    state.showImages = !state.showImages;
    renderMessage(state.selectedMessage);
  });

  $('account-select').addEventListener('change', async (event) => {
    const address = event.target.value;
    try {
      const data = await api('/api/accounts/select', {
        method: 'POST',
        body: JSON.stringify({ address }),
      });
      applyState(data);
      state.messages = [];
      state.total = 0;
      state.selectedId = null;
      state.selectedMessage = null;
      resetReader();
      await loadMessages();
    } catch (error) {
      toast(error.message, 'error');
      event.target.value = state.account?.address || '';
    }
  });
}

function startAutoRefresh() {
  clearInterval(state.refreshTimer);
  state.refreshTimer = setInterval(() => {
    if (!document.hidden && state.account) loadMessages({ silent: true });
  }, 10_000);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && state.account) loadMessages({ silent: true });
  });
}

async function init() {
  initTheme();
  loadScanHistory();
  bindUI();
  renderScanResults();
  zipRenderFiles();
  zipRenderArchive();
  startAutoRefresh();
  try {
    const data = await api('/api/state');
    applyState(data);
    setQrContent(state.qrContent);
    setQrDesign(state.qrDesign);
    setQrLogoCat(state.qrLogoCat);
    $('qr-logo-hint').textContent = defaultLogoHint();
    switchView(window.location.hash.slice(1) || 'home');
    if (state.account) {
      resetReader();
      await loadMessages();
    } else {
      resetReader();
      setStatus('No inbox yet');
    }
  } catch (error) {
    toast(error.message, 'error');
    setStatus('Could not reach the local server.');
  }
}

document.addEventListener('DOMContentLoaded', init);
