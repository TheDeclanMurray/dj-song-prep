/**
 * Small helpers for building the page. Text always goes in as text, never HTML, because track
 * names and comments can contain anything.
 */

const TOAST_MS = 5000;
let toastTimer = null;

/** @param {string} id @returns {HTMLElement} */
export function byId(id) { return document.getElementById(id); }

/**
 * Build an element.
 * @param {string} tag
 * @param {Object} [props] - `text`, `on` ({event: handler}), `data`, or element properties and
 *   attributes. Null and undefined values are skipped.
 * @param {...(Node|string)} children
 * @returns {HTMLElement}
 */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.entries(props).forEach(([name, value]) => {
    if (value === null || value === undefined) return;
    if (name === 'text') node.textContent = value;
    else if (name === 'on') Object.entries(value).forEach(([event, handler]) => node.addEventListener(event, handler));
    else if (name === 'data') Object.assign(node.dataset, value);
    else if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  });
  node.append(...children.filter((child) => child !== null));
  return node;
}

/** @param {string} text @param {Function} onclick @param {Object} [props] @returns {HTMLButtonElement} */
export function button(text, onclick, props = {}) { return el('button', { type: 'button', text, on: { click: onclick }, ...props }); }

/** @param {string} label - May be '' @param {...Node} children @returns {HTMLElement} A labelled line of controls. */
export function row(label, ...children) {
  return el('div', { className: 'row' }, label ? el('span', { className: 'lead', text: label }) : null, ...children);
}

/** @param {string} text @param {boolean} [isWarning] @returns {HTMLElement} */
export function hint(text, isWarning = false) { return el('p', { className: isWarning ? 'hint warn' : 'hint', text }); }

/** Show a short message. @param {string} text @param {boolean} [isError] */
export function toast(text, isError = false) {
  const box = byId('toast');
  box.textContent = text;
  box.className = isError ? 'error' : '';
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, TOAST_MS);
}

/** @param {number} seconds @returns {string} Such as "3:07.25". */
export function clock(seconds) {
  const hundredths = Math.round(seconds * 100);
  const rest = (hundredths % 6000) / 100;
  return `${Math.floor(hundredths / 6000)}:${rest.toFixed(2).padStart(5, '0')}`;
}

/**
 * Call the server.
 * @param {string} method
 * @param {string} path - Below /api
 * @param {Object|Blob} [body] - Objects are sent as JSON
 * @returns {Promise<Response>}
 * @throws {Error} With the server's message when it refuses
 */
export async function request(method, path, body) {
  const isRaw = body instanceof Blob;
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { 'Content-Type': isRaw ? 'application/xml' : 'application/json' } : {},
    body: !body || isRaw ? body : JSON.stringify(body),
  });
  if (response.ok) return response;
  const problem = await response.json().catch(() => ({}));
  // Validation errors come as a list; other errors as plain text.
  const detail = Array.isArray(problem.detail) ? problem.detail.map((item) => item.msg).join('; ') : problem.detail;
  throw new Error(detail || `The server returned an error (${response.status})`);
}

/** Same as request, returning the JSON reply. */
export async function api(method, path, body) { return (await request(method, path, body)).json(); }
