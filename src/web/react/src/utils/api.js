// ── Client API de l'interface React ────────────────────────────────────────────
// Contrat d'authentification de l'API (src/web/back/main.py) :
//   POST /auth/login    → { access_token (15 min), refresh_token (7 j), id, nom, role }
//   POST /auth/refresh  ← { refresh_token } → { access_token, refresh_token }
// Le jeton d'accès ne vit qu'en mémoire, jamais dans le stockage du navigateur.
// Le jeton de rafraîchissement est gardé dans sessionStorage : la session survit à un
// rechargement de l'onglet mais disparaît à sa fermeture (jamais dans localStorage).
// En développement, Vite proxifie /api vers FastAPI (vite.config.js) : même origine qu'en production.
const API = '/api';
const CLE_REFRESH = 'tg_refresh';

let accessToken = null;
let refreshing = null; // une seule demande de renouvellement à la fois

function lireRefresh() {
  try { return sessionStorage.getItem(CLE_REFRESH); } catch { return null; }
}
function ecrireRefresh(jeton) {
  try {
    if (jeton) sessionStorage.setItem(CLE_REFRESH, jeton);
    else sessionStorage.removeItem(CLE_REFRESH);
  } catch { /* stockage indisponible : la session ne survivra pas au rechargement */ }
}

export function setAccessToken(token) { accessToken = token; }
export function clearTokens() { accessToken = null; ecrireRefresh(null); }
export function hasToken() { return !!accessToken; }

async function lireMoi() {
  const r = await fetch(API + '/me', { headers: { Authorization: 'Bearer ' + accessToken } });
  if (!r.ok) return null;
  const u = await r.json();
  return { id: u.id, nom: u.nom, role: u.role };
}

/** Renouvelle le jeton d'accès. Renvoie l'utilisateur ({ id, nom, role }) ou null. */
export function refreshSession() {
  if (!refreshing) {
    const jeton = lireRefresh();
    if (!jeton) return Promise.resolve(null);
    refreshing = fetch(API + '/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: jeton }),
    })
      .then(async r => {
        if (!r.ok) { clearTokens(); return null; }
        const data = await r.json();
        accessToken = data.access_token;
        ecrireRefresh(data.refresh_token);
        return lireMoi();
      })
      .catch(() => null)
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

/** Ouvre une session. */
export async function loginRequest(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const r = await fetch(API + '/auth/login', { method: 'POST', body: form });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw data;
  accessToken = data.access_token;
  ecrireRefresh(data.refresh_token);
  return { id: data.id, nom: data.nom, role: data.role };
}

/** Ferme la session : l'API n'a pas d'état de session, on oublie les jetons. */
export async function logoutRequest() {
  clearTokens();
}

async function send(method, path, body) {
  const isForm = body instanceof FormData;
  // FormData : le navigateur fixe lui-même le Content-Type multipart (avec la frontière)
  const headers = isForm || !body ? {} : { 'Content-Type': 'application/json' };
  if (accessToken) headers['Authorization'] = 'Bearer ' + accessToken;
  const opts = { method, headers };
  if (body) opts.body = isForm ? body : JSON.stringify(body);
  return fetch(API + path, opts);
}

export async function apiFetch(method, path, body) {
  let r = await send(method, path, body);
  // 401 : jeton d'accès expiré → un renouvellement, puis une seule nouvelle tentative
  if (r.status === 401) {
    const user = await refreshSession();
    if (!user) {
      window.dispatchEvent(new Event('auth:logout'));
      throw { detail: 'Votre session a expiré. Reconnectez-vous.' };
    }
    r = await send(method, path, body);
  }
  if (!r.ok) throw await r.json().catch(() => ({ detail: `Erreur ${r.status}` }));
  return r.status === 204 ? null : r.json();
}

/** Envoi de fichiers (FormData) : même logique d'authentification que apiFetch. */
export function apiUpload(path, formData) {
  return apiFetch('POST', path, formData);
}
