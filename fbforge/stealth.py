# fbforge/fbforge/stealth.py
import json

STEALTH_TEMPLATE = r"""
(() => {
  const FP = __FP__;
  const nativeText = (name) => 'function ' + name + '() { [native code] }';
  const masked = new WeakMap();
  const mark = (fn, name) => {
    try { masked.set(fn, nativeText(name || (fn && fn.name) || '')); } catch (e) {}
    return fn;
  };
  const _toString = Function.prototype.toString;
  mark(_toString, 'toString');
  const toStr = function () {
    if (masked.has(this)) return masked.get(this);
    return _toString.call(this);
  };
  mark(toStr, 'toString');
  try {
    Object.defineProperty(Function.prototype, 'toString', {
      value: toStr, writable: true, configurable: true,
    });
  } catch (e) {}
  const hide = (obj, prop, value) => {
    const getter = mark(function () { return value; }, 'get ' + prop);
    try {
      Object.defineProperty(obj, prop, { get: getter, configurable: true });
    } catch (e) {
      try { obj[prop] = value; } catch (e2) {}
    }
  };
  const hideFn = (obj, prop, fn, name) => hide(obj, prop, mark(fn, name || prop));

  hide(Navigator.prototype, 'webdriver', undefined);
  hide(Navigator.prototype, 'language', 'en-US');
  hide(Navigator.prototype, 'languages', FP.languages);
  hide(Navigator.prototype, 'platform', FP.platform);
  hide(Navigator.prototype, 'vendor', 'Google Inc.');
  hide(Navigator.prototype, 'hardwareConcurrency', FP.cores);
  hide(Navigator.prototype, 'deviceMemory', FP.memory);
  hide(Navigator.prototype, 'maxTouchPoints', FP.touch_points);
  hide(Navigator.prototype, 'doNotTrack', null);
  hide(Navigator.prototype, 'pdfViewerEnabled', true);
  hide(Navigator.prototype, 'onLine', true);
  hide(Navigator.prototype, 'cookieEnabled', true);

  const buildPlugins = () => {
    const specs = [
      ['PDF Viewer', 'internal-pdf-viewer', 'Portable Document Format', 'application/pdf', 'pdf'],
      ['Chrome PDF Viewer', 'internal-pdf-viewer', 'Portable Document Format', 'application/pdf', 'pdf'],
      ['Chromium PDF Viewer', 'internal-pdf-viewer', 'Portable Document Format', 'application/pdf', 'pdf'],
      ['Microsoft Edge PDF Viewer', 'internal-pdf-viewer', 'Portable Document Format', 'application/pdf', 'pdf'],
      ['WebKit built-in PDF', 'internal-pdf-viewer', 'Portable Document Format', 'application/pdf', 'pdf'],
    ];
    const entries = [];
    for (const spec of specs) {
      const mime = {
        type: spec[3], suffixes: spec[4], description: spec[2], enabledPlugin: null,
      };
      const plugin = {
        name: spec[0], filename: spec[1], description: spec[2],
        length: 1, 0: mime,
        item: mark((i) => (i === 0 ? mime : null), 'item'),
        namedItem: mark((n) => (n === spec[3] ? mime : null), 'namedItem'),
      };
      mime.enabledPlugin = plugin;
      entries.push({ plugin, mime });
    }
    const list = { length: entries.length };
    entries.forEach((entry, i) => {
      list[i] = entry.plugin;
      list[entry.plugin.name] = entry.plugin;
    });
    list.item = mark((i) => (entries[i] ? entries[i].plugin : null), 'item');
    list.namedItem = mark((n) => {
      const hit = entries.find((e) => e.plugin.name === n);
      return hit ? hit.plugin : null;
    }, 'namedItem');
    list.refresh = mark(() => {}, 'refresh');
    try { Object.setPrototypeOf(list, PluginArray.prototype); } catch (e) {}
    return { list, entries };
  };
  const built = buildPlugins();
  const mimeList = (() => {
    const entries = built.entries;
    const list = { length: entries.length };
    entries.forEach((entry, i) => {
      list[i] = entry.mime;
      list[entry.mime.type] = entry.mime;
    });
    list.item = mark((i) => (entries[i] ? entries[i].mime : null), 'item');
    list.namedItem = mark((n) => {
      const hit = entries.find((e) => e.mime.type === n);
      return hit ? hit.mime : null;
    }, 'namedItem');
    try { Object.setPrototypeOf(list, MimeTypeArray.prototype); } catch (e) {}
    return list;
  })();
  hide(Navigator.prototype, 'plugins', built.list);
  hide(Navigator.prototype, 'mimeTypes', mimeList);

  const uaBrands = (FP.brands || []).map((b) => ({ brand: b.brand, version: String(b.version) }));
  const fullVersionList = (FP.brands || []).map((b) => ({
    brand: b.brand, version: FP.major + '.0.0.0',
  }));
  const uaData = {
    brands: uaBrands,
    mobile: false,
    platform: FP.ua_platform,
    getHighEntropyValues: mark(async (hints) => ({
      brands: uaBrands,
      mobile: false,
      platform: FP.ua_platform,
      platformVersion: FP.platform_version,
      architecture: 'x86',
      bitness: '64',
      model: '',
      uaFullVersion: FP.major + '.0.0.0',
      fullVersionList,
      wow64: false,
    }), 'getHighEntropyValues'),
    toJSON: mark(() => ({ brands: uaBrands, mobile: false, platform: FP.ua_platform }), 'toJSON'),
  };
  hide(Navigator.prototype, 'userAgentData', uaData);

  hide(Screen.prototype, 'width', FP.width);
  hide(Screen.prototype, 'height', FP.height);
  hide(Screen.prototype, 'availWidth', FP.avail_width);
  hide(Screen.prototype, 'availHeight', FP.avail_height);
  hide(Screen.prototype, 'colorDepth', FP.color_depth);
  hide(Screen.prototype, 'pixelDepth', FP.color_depth);
  hide(Screen.prototype, 'orientation', {
    type: FP.width >= FP.height ? 'landscape-primary' : 'portrait-primary',
    angle: 0,
    onchange: null,
    addEventListener: mark(() => {}, 'addEventListener'),
    removeEventListener: mark(() => {}, 'removeEventListener'),
  });
  hide(window, 'devicePixelRatio', FP.pixel_ratio);
  hide(window, 'outerWidth', FP.outer_width);
  hide(window, 'outerHeight', FP.outer_height);
  hide(window, 'innerWidth', FP.inner_width);
  hide(window, 'innerHeight', FP.inner_height);
  hide(window, 'screenX', 0);
  hide(window, 'screenY', 0);
  hide(window, 'screenLeft', 0);
  hide(window, 'screenTop', 0);

  hide(document, 'hidden', false);
  hide(document, 'visibilityState', 'visible');
  hideFn(Document.prototype, 'hasFocus', function () { return true; }, 'hasFocus');

  const patchGL = (Ctx) => {
    if (!Ctx) return;
    const proto = Ctx.prototype;
    const getParameter = proto.getParameter;
    hideFn(proto, 'getParameter', function (p) {
      if (p === 37445) return FP.webgl_vendor;
      if (p === 37446) return FP.webgl_renderer;
      if (p === 7938) return 'WebGL 1.0 (OpenGL ES 2.0 Chromium)';
      if (p === 35724) return 'WebGL GLSL ES 1.0 (OpenGL ES GLSL ES 1.0 Chromium)';
      return getParameter.call(this, p);
    }, 'getParameter');
    const getExtension = proto.getExtension;
    hideFn(proto, 'getExtension', function (name) {
      if (name === 'WEBGL_debug_renderer_info') {
        return { UNMASKED_VENDOR_WEBGL: 37445, UNMASKED_RENDERER_WEBGL: 37446 };
      }
      return getExtension.call(this, name);
    }, 'getExtension');
    const getSupportedExtensions = proto.getSupportedExtensions;
    hideFn(proto, 'getSupportedExtensions', function () {
      const list = getSupportedExtensions.call(this) || [];
      if (!list.includes('WEBGL_debug_renderer_info')) list.push('WEBGL_debug_renderer_info');
      return list;
    }, 'getSupportedExtensions');
  };
  patchGL(window.WebGLRenderingContext);
  patchGL(window.WebGL2RenderingContext);

  const noise = (seed, i) => {
    const x = Math.sin(seed * 9301.0 + i * 49297.0) * 43758.5453;
    return (x - Math.floor(x)) - 0.5;
  };
  const pixelNoise = (data, seed) => {
    for (let i = 0; i < data.length; i += 4) {
      const n = Math.round(noise(seed, i) * 2);
      data[i] = (data[i] + n) & 255;
      data[i + 1] = (data[i + 1] + n) & 255;
      data[i + 2] = (data[i + 2] + n) & 255;
    }
    return data;
  };
  const canvasTouched = new WeakSet();
  const cnv = HTMLCanvasElement.prototype;
  const origDataURL = cnv.toDataURL;
  hideFn(cnv, 'toDataURL', function () {
    try {
      const ctx = this.getContext('2d');
      if (ctx && this.width && this.height && !canvasTouched.has(this)) {
        canvasTouched.add(this);
        const img = ctx.getImageData(0, 0, this.width, this.height);
        ctx.putImageData(
          new ImageData(pixelNoise(img.data, FP.canvas_seed), this.width, this.height), 0, 0
        );
      }
    } catch (e) {}
    return origDataURL.apply(this, arguments);
  }, 'toDataURL');
  const origBlob = cnv.toBlob;
  hideFn(cnv, 'toBlob', function () {
    try {
      const ctx = this.getContext('2d');
      if (ctx && this.width && this.height && !canvasTouched.has(this)) {
        canvasTouched.add(this);
        const img = ctx.getImageData(0, 0, this.width, this.height);
        ctx.putImageData(
          new ImageData(pixelNoise(img.data, FP.canvas_seed), this.width, this.height), 0, 0
        );
      }
    } catch (e) {}
    return origBlob.apply(this, arguments);
  }, 'toBlob');
  const origGetImage = CanvasRenderingContext2D.prototype.getImageData;
  hideFn(CanvasRenderingContext2D.prototype, 'getImageData', function (x, y, w, h) {
    const out = origGetImage.call(this, x, y, w, h);
    try { pixelNoise(out.data, (FP.canvas_seed * 1e6 + x * 31 + y * 17 + w * 7 + h * 3) % 1); } catch (e) {}
    return out;
  }, 'getImageData');

  const AudioCtor = window.AudioContext || window.webkitAudioContext;
  if (AudioCtor && window.AudioBuffer && window.AnalyserNode) {
    const getChannelData = AudioBuffer.prototype.getChannelData;
    hideFn(AudioBuffer.prototype, 'getChannelData', function (channel) {
      const data = getChannelData.call(this, channel);
      try {
        const n = Math.min(data.length, 8192);
        for (let i = 0; i < n; i++) data[i] += noise(FP.audio_seed, i) * 5e-7;
      } catch (e) {}
      return data;
    }, 'getChannelData');
    const getFloat = AnalyserNode.prototype.getFloatFrequencyData;
    hideFn(AnalyserNode.prototype, 'getFloatFrequencyData', function (array) {
      getFloat.call(this, array);
      try {
        for (let i = 0; i < array.length; i++) array[i] += noise(FP.audio_seed, i) * 0.01;
      } catch (e) {}
    }, 'getFloatFrequencyData');
  }

  const fixedRectTags = new Set(['INPUT', 'BUTTON', 'SELECT', 'TEXTAREA', 'A', 'LABEL', 'FORM', 'OPTION']);
  const getRect = Element.prototype.getBoundingClientRect;
  hideFn(Element.prototype, 'getBoundingClientRect', function () {
    const rect = getRect.call(this);
    if (fixedRectTags.has(this.tagName)) return rect;
    const dx = noise(FP.rect_seed, 7) * 0.08;
    const dy = noise(FP.rect_seed, 13) * 0.08;
    try {
      return new DOMRect(rect.x + dx, rect.y + dy, rect.width, rect.height);
    } catch (e) {
      return rect;
    }
  }, 'getBoundingClientRect');

  if (!window.chrome) window.chrome = {};
  if (!window.chrome.runtime) window.chrome.runtime = {};
  hideFn(window.chrome, 'loadTimes', () => ({
    requestTime: performance.timing.navigationStart / 1000,
    startLoadTime: performance.timing.navigationStart / 1000,
    commitLoadTime: performance.timing.responseStart / 1000,
    finishDocumentLoadTime: performance.timing.domContentLoadedEventEnd / 1000,
    finishLoadTime: performance.timing.loadEventEnd / 1000,
    firstPaintTime: (performance.timing.responseStart + 80) / 1000,
    firstPaintAfterLoadTime: 0,
    navigationType: 'Other',
    wasFetchedViaSpdy: true,
    wasNpnNegotiated: true,
    npnNegotiatedProtocol: 'h2',
    wasAlternateProtocolAvailable: false,
    connectionInfo: 'h2',
  }), 'loadTimes');
  hideFn(window.chrome, 'csi', () => ({
    onloadT: performance.timing.domContentLoadedEventEnd,
    startE: performance.timing.navigationStart,
    pageT: performance.now(),
    tran: 15,
  }), 'csi');
  if (!window.chrome.app) {
    window.chrome.app = {
      isInstalled: false,
      InstallState: { DISABLED: 'disabled', INSTALLED: 'installed', NOT_INSTALLED: 'not_installed' },
      RunningState: { CANNOT_RUN: 'cannot_run', READY_TO_RUN: 'ready_to_run', RUNNING: 'running' },
      getDetails: mark(() => null, 'getDetails'),
      getIsInstalled: mark(() => false, 'getIsInstalled'),
      runningState: mark(() => 'cannot_run', 'runningState'),
    };
  }

  const permissionsQuery = navigator.permissions && navigator.permissions.query;
  if (permissionsQuery) {
    const patchedQuery = function (descriptor) {
      if (descriptor && descriptor.name === 'notifications') {
        return Promise.resolve({ state: Notification.permission, onchange: null });
      }
      return permissionsQuery.call(navigator.permissions, descriptor);
    };
    hideFn(navigator.permissions, 'query', patchedQuery, 'query');
  }

  try {
    hide(Notification, 'permission', 'default');
  } catch (e) {}
  if (window.Notification) {
    hideFn(Notification, 'requestPermission', function (cb) {
      if (typeof cb === 'function') cb('default');
      return Promise.resolve('default');
    }, 'requestPermission');
  }

  if (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices) {
    hideFn(navigator.mediaDevices, 'enumerateDevices', async () => ([
      { deviceId: 'default', kind: 'audioinput', label: '', groupId: 'default' },
      { deviceId: 'default', kind: 'audiooutput', label: '', groupId: 'default' },
      { deviceId: 'default', kind: 'videoinput', label: '', groupId: 'default' },
    ]), 'enumerateDevices');
  }

  try {
    hide(navigator, 'connection', {
      effectiveType: '4g', rtt: 50, downlink: 10, saveData: false,
      downlinkMax: Infinity, type: 'wifi',
      addEventListener: mark(() => {}, 'addEventListener'),
      removeEventListener: mark(() => {}, 'removeEventListener'),
    });
  } catch (e) {}

  if (navigator.getBattery) {
    hideFn(Navigator.prototype, 'getBattery', async () => ({
      charging: true,
      chargingTime: 0,
      dischargingTime: Infinity,
      level: 1,
      onchargingchange: null,
      onchargingtimechange: null,
      ondischargingtimechange: null,
      onlevelchange: null,
      addEventListener: mark(() => {}, 'addEventListener'),
      removeEventListener: mark(() => {}, 'removeEventListener'),
    }), 'getBattery');
  }

  try {
    Object.keys(window)
      .filter((k) => /^cdc_|^\$cdc_|^webdriver|^_?selenium|^domAutomation|^__webdriver|^__driver|^__fxdriver|^callPhantom|^_phantom|^__nightmare|^__lastWatir/i.test(k))
      .forEach((k) => { try { delete window[k]; } catch (e) {} });
  } catch (e) {}

  try { window.name = window.name || ''; } catch (e) {}
})();
"""

SET_VALUE_JS = r"""
const el = arguments[0], value = arguments[1];
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
if (!el || !vis(el)) return false;
try { el.focus(); } catch (e) {}
if (el.isContentEditable) {
  el.textContent = value;
  el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
  try { el.dispatchEvent(new FocusEvent('blur', { bubbles: true })); } catch (e) {}
  return el.textContent === value;
}
const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
const desc = Object.getOwnPropertyDescriptor(proto, 'value');
if (desc && desc.set) desc.set.call(el, value); else el.value = value;
el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
el.dispatchEvent(new Event('change', { bubbles: true }));
try { el.dispatchEvent(new FocusEvent('blur', { bubbles: true })); } catch (e) {}
return el.value === value;
"""

BULK_FILL_JS = r"""
const payload = arguments[0] || {};
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const usable = (e) => vis(e) && !e.disabled && !e.readOnly;
const findFirst = (selectors) => {
  for (const sel of selectors) {
    let list = [];
    try { list = [...document.querySelectorAll(sel)]; } catch (e) { continue; }
    const hit = list.find(usable);
    if (hit) return hit;
  }
  return null;
};
const setValue = (el, value) => {
  if (!el) return false;
  try { el.focus(); } catch (e) {}
  if (el.isContentEditable) {
    el.textContent = value;
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    return el.textContent === value;
  }
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const desc = Object.getOwnPropertyDescriptor(proto, 'value');
  if (desc && desc.set) desc.set.call(el, value); else el.value = value;
  el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  try { el.dispatchEvent(new FocusEvent('blur', { bubbles: true })); } catch (e) {}
  return el.value === value;
};
const textInputs = () => [...document.querySelectorAll('input')].filter((e) => {
  if (!usable(e)) return false;
  const t = (e.getAttribute('type') || '').toLowerCase();
  return t === '' || t === 'text' || t === 'email' || t === 'tel';
});
const result = { filled: [], missing: [] };
const assign = (name, value, selectors) => {
  if (!value) return;
  let el = findFirst(selectors);
  if (!el) return;
  if (setValue(el, value)) result.filled.push(name);
  else result.missing.push(name);
};

assign('first', payload.first, [
  'input[autocomplete="given-name"]',
  'input[name="firstname"]',
  'input[aria-label*="First name" i]',
  'input[id*="firstname" i]',
]);
assign('last', payload.last, [
  'input[autocomplete="family-name"]',
  'input[name="lastname"]',
  'input[aria-label*="Last name" i]',
  'input[id*="lastname" i]',
]);

let contact = findFirst([
  'input[autocomplete="email"]',
  'input[name="reg_email__"]',
  'input[aria-label*="Mobile number" i]',
  'input[aria-label*="Email" i]',
  'input[aria-label*="Mobile" i]',
]);
if (!contact) {
  const listed = textInputs();
  contact = listed.find((e) => /email|mobile|phone|number/i.test(
    (e.getAttribute('aria-label') || '') + ' ' + (e.getAttribute('placeholder') || '') + ' ' + (e.name || '')
  )) || null;
}
if (contact) {
  if (setValue(contact, payload.email)) result.filled.push('email');
  else result.missing.push('email');
} else {
  result.missing.push('email');
}

const confirm = findFirst([
  'input[name="reg_email_confirmation__"]',
  'input[aria-label*="Confirm" i]',
  'input[aria-label*="Re-enter" i]',
  'input[autocomplete="email"][aria-label*="Confirm" i]',
]);
if (confirm) {
  if (setValue(confirm, payload.email2 || payload.email)) result.filled.push('email2');
  else result.missing.push('email2');
}

let password = findFirst([
  'input[autocomplete="new-password"]',
  'input[name="reg_passwd__"]',
  'input[type="password"]',
]);
if (!password) {
  password = [...document.querySelectorAll('input[type="password"]')].find(usable) || null;
}
if (password) {
  if (setValue(password, payload.password)) result.filled.push('password');
  else result.missing.push('password');
} else {
  result.missing.push('password');
}
return result;
"""

STATE_PROBE_JS = r"""
const cfg = arguments[0] || {};
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const bodyEl = document.body;
const body = ((bodyEl && bodyEl.innerText) || '').toLowerCase();
const url = location.href;
let codeField = false;
for (const sel of (cfg.selectors || [])) {
  try {
    if ([...document.querySelectorAll(sel)].some(vis)) { codeField = true; break; }
  } catch (e) {}
}
if (!codeField) {
  const split = [...document.querySelectorAll('input[maxlength="1"]')].filter(vis);
  if (split.length >= 4) codeField = true;
}
if (!codeField && Array.isArray(cfg.hints) && cfg.hints.some((h) => body.includes(h))) {
  const boxes = [...document.querySelectorAll('input, textarea, [contenteditable="true"], [role="textbox"]')].filter((e) => {
    if (!vis(e) || e.disabled || e.readOnly) return false;
    if (e.isContentEditable) return true;
    const t = (e.type || '').toLowerCase();
    return t === '' || t === 'text' || t === 'tel' || t === 'number';
  });
  if (boxes.length) codeField = true;
}
let alertText = '';
for (const node of document.querySelectorAll('[role="alert"]')) {
  if (!vis(node)) continue;
  alertText += ' ' + ((node.innerText || node.textContent || '').trim());
}
alertText = alertText.trim().slice(0, 300).toLowerCase();
const captcha = !!document.querySelector(
  'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="arkose"], iframe[src*="funcaptcha"]'
);
return {
  url,
  code: codeField,
  captcha,
  checkpoint: url.toLowerCase().includes('checkpoint')
    || body.includes('confirm your identity')
    || body.includes('upload a photo of yourself'),
  error: /error|valid|incorrect|wrong/.test(alertText),
  alert: alertText,
};
"""

FILL_OTP_JS = r"""
const digits = String(arguments[0] || '').replace(/\D/g, '');
const selectors = arguments[1] || [];
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const usable = (e) => vis(e) && !e.disabled && !e.readOnly;
const setValue = (el, value) => {
  try { el.focus(); } catch (e) {}
  if (el.isContentEditable) {
    el.textContent = value;
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    return el.textContent === value;
  }
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const desc = Object.getOwnPropertyDescriptor(proto, 'value');
  if (desc && desc.set) desc.set.call(el, value); else el.value = value;
  el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  return el.value === value;
};
let filled = 0;
const split = [...document.querySelectorAll('input[maxlength="1"]')].filter(usable);
if (split.length >= 4) {
  split.forEach((el, i) => {
    if (i < digits.length && setValue(el, digits[i])) filled += 1;
  });
} else {
  let box = null;
  for (const sel of selectors) {
    try {
      box = [...document.querySelectorAll(sel)].find(usable);
    } catch (e) { box = null; }
    if (box) break;
  }
  if (!box) {
    box = [...document.querySelectorAll(
      'input[type="text"], input[type="tel"], input[inputmode], [contenteditable="true"], [role="textbox"]'
    )].find(usable);
  }
  if (box && setValue(box, digits)) filled = 1;
}
let submitted = false;
const labels = ['Continue', 'Confirm', 'Next', 'Verify', 'Submit', 'Done'];
for (const label of labels) {
  const hit = [...document.querySelectorAll('button, input[type="submit"], [role="button"]')].find((e) =>
    usable(e) && ((e.innerText || e.value || '').trim().toLowerCase() === label.toLowerCase())
  );
  if (hit) { hit.scrollIntoView({ block: 'center' }); hit.click(); submitted = true; break; }
}
if (!submitted) {
  const named = document.querySelector(
    'button[name="confirm"], button[type="submit"], input[type="submit"], button[name="submit"]'
  );
  if (named && usable(named)) { named.click(); submitted = true; }
}
return { filled, submitted };
"""

SUBMIT_JS = r"""
const labels = (arguments[0] || []).map((s) => String(s).toLowerCase());
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const candidates = [...document.querySelectorAll('button, input[type="submit"], [role="button"]')].filter(vis);
for (const label of labels) {
  const hit = candidates.find((e) =>
    ((e.innerText || e.value || '').trim().toLowerCase() === label)
  );
  if (hit) { hit.scrollIntoView({ block: 'center' }); hit.click(); return label; }
}
const named = document.querySelector(
  'button[name="websubmit"], input[name="websubmit"], button[name="submit"], input[name="submit"], button[type="submit"], input[type="submit"]'
);
if (named && vis(named)) { named.scrollIntoView({ block: 'center' }); named.click(); return 'named'; }
const form = document.querySelector('form');
if (form) {
  const btn = form.querySelector('button, input[type="submit"]');
  if (btn) { btn.click(); return 'form'; }
}
return '';
"""

OPEN_COMBO_JS = r"""
const labels = (arguments[0] || []).map((s) => String(s).toLowerCase());
const combos = [...document.querySelectorAll('div[role="combobox"]')];
const combo = combos.find((e) => {
  const aria = (e.getAttribute('aria-label') || '').toLowerCase();
  return labels.some((label) => aria.includes(label));
});
if (!combo) return false;
if (combo.getAttribute('aria-expanded') === 'true') return true;
combo.scrollIntoView({ block: 'center' });
combo.click();
combo.focus();
return true;
"""

PICK_OPTION_JS = r"""
const wanted = (arguments[0] || []).map((s) => String(s).trim().toLowerCase());
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const options = [...document.querySelectorAll('[role="option"]')].filter(vis);
const norm = (t) => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
let hit = options.find((o) => {
  const text = norm(o.innerText || o.textContent);
  return wanted.includes(text) || wanted.includes(text.split('\n')[0].trim());
});
if (!hit) {
  hit = options.find((o) =>
    wanted.some((w) => norm(o.innerText || o.textContent).startsWith(w))
  );
}
if (!hit) return false;
hit.scrollIntoView({ block: 'center' });
hit.click();
return true;
"""

SET_SELECT_JS = r"""
const values = arguments[0] || {};
const set = (name, value) => {
  const el = document.querySelector('select[name="' + name + '"]');
  if (!el) return false;
  el.value = String(value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  return el.value === String(value);
};
return {
  month: set('birthday_month', values.month),
  day: set('birthday_day', values.day),
  year: set('birthday_year', values.year),
};
"""

CLICK_SEX_JS = r"""
const value = String(arguments[0] || '');
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const byValue = document.querySelector('input[name="sex"][value="' + value + '"]');
if (byValue) { byValue.click(); return true; }
const label = value === '1' ? 'Female' : 'Male';
const hit = [...document.querySelectorAll('label, span')].find((e) =>
  vis(e) && (e.innerText || '').trim().toLowerCase() === label.toLowerCase()
);
if (hit) { hit.click(); return true; }
return false;
"""

CHECKPOINT_JS = r"""
const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
const labels = [
  'continue', 'next', 'not now', 'skip', 'done', 'okay', 'ok',
  'trust this device', 'try another way', 'confirm', 'got it',
  'save', 'close', 'cancel', 'back',
];
const candidates = [...document.querySelectorAll('button, [role="button"], input[type="submit"], a[role="button"]')].filter(vis);
let clicked = '';
for (const label of labels) {
  const hit = candidates.find((e) =>
    ((e.innerText || e.value || e.getAttribute('aria-label') || '').trim().toLowerCase() === label)
  );
  if (hit) {
    hit.scrollIntoView({ block: 'center' });
    hit.click();
    clicked = label;
    break;
  }
}
if (!clicked) {
  const box = document.querySelector('input[type="checkbox"]:not([disabled])');
  if (box && !box.checked) { box.click(); clicked = 'checkbox'; }
}
return clicked;
"""

USERNAME_JS = r"""
const done = arguments[arguments.length - 1];
fetch('/me', { redirect: 'follow', credentials: 'include' })
  .then((r) => done(r.url || ''))
  .catch(() => done(''));
"""


def build_stealth(fp):
    return STEALTH_TEMPLATE.replace("__FP__", json.dumps(fp, ensure_ascii=False))
