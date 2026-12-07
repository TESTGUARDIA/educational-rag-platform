import { useState, useEffect, useCallback } from 'react';
import { loginRequest, logoutRequest, refreshSession, clearTokens } from '../utils/api';

export function useAuth() {
  const [me, setMe]           = useState(null);   // { id, nom, role }
  const [restoring, setRestoring] = useState(true); // session en cours de restauration au chargement
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState('');
  const [notice, setNotice]   = useState('');

  // Au chargement : la session survit au rechargement grâce au jeton de rafraîchissement (sessionStorage)
  useEffect(() => {
    let alive = true;
    refreshSession().then(user => { if (alive) { setMe(user); setRestoring(false); } });
    return () => { alive = false; };
  }, []);

  // Déconnexion forcée (session expirée ou compte supprimé)
  useEffect(() => {
    const handler = () => { clearTokens(); setMe(null); setNotice('Votre session a expiré. Reconnectez-vous.'); };
    window.addEventListener('auth:logout', handler);
    return () => window.removeEventListener('auth:logout', handler);
  }, []);

  const login = useCallback(async (email, password) => {
    setLoading(true); setError(''); setNotice('');
    try {
      setMe(await loginRequest(email, password));
    } catch (e) {
      setError(typeof e?.detail === 'string' ? e.detail : 'Identifiants incorrects');
    } finally {
      setLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    await logoutRequest();
    setMe(null);
  }, []);

  return { me, login, logout, loading, error, notice, restoring };
}
