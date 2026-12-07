import { useState, useRef, useEffect } from 'react';
import Logo from '../components/Logo';

// Le rôle vient du compte : plus de choix d'espace sans effet sur l'écran de connexion.
// L'indice de démonstration n'apparaît que si VITE_DEMO_HINT est défini au build (ENF-03).
const DEMO_HINT = import.meta.env.VITE_DEMO_HINT;

export default function Login({ onLogin, loading, error, notice }) {
  const [email, setEmail] = useState('');
  const [pass, setPass]   = useState('');
  const errRef = useRef(null);

  // En cas d'erreur, le focus va sur le message pour qu'il soit lu immédiatement (WCAG 3.3.1)
  useEffect(() => { if (error && errRef.current) errRef.current.focus(); }, [error]);

  function handleSubmit(e) {
    e.preventDefault();
    onLogin(email.trim(), pass);
  }

  return (
    <main className="login">
      <div className="login-card">
        <div style={{ marginBottom: 30 }}><Logo variant="stacked" size={56} /></div>

        <h1 style={{ fontSize: 24, marginBottom: 6 }}>Connexion</h1>
        <p style={{ color: 'var(--mu)', fontSize: 14, marginBottom: 24 }}>
          Votre espace (enseignant, élève ou administrateur) s'ouvre selon votre compte.
        </p>

        {notice && !error && <p className="msg msg-info" role="status">{notice}</p>}
        {error && (
          <p className="msg msg-err" role="alert" tabIndex={-1} ref={errRef} id="login-err">{error}</p>
        )}

        <form onSubmit={handleSubmit} noValidate={false}>
          <div className="fg">
            <label htmlFor="linput">Adresse e-mail</label>
            <input id="linput" type="email" value={email} onChange={e => setEmail(e.target.value)}
              placeholder="prenom.nom@etablissement.fr" autoComplete="email" required
              aria-invalid={error ? 'true' : undefined} aria-describedby={error ? 'login-err' : undefined} />
          </div>
          <div className="fg">
            <label htmlFor="pinput">Mot de passe</label>
            <input id="pinput" type="password" value={pass} onChange={e => setPass(e.target.value)}
              autoComplete="current-password" required
              aria-invalid={error ? 'true' : undefined} aria-describedby={error ? 'login-err' : undefined} />
          </div>
          <button type="submit" className="btn btn-primary btn-full" disabled={loading}>
            {loading ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>

        {DEMO_HINT && (
          <p style={{ textAlign: 'center', fontSize: 12, color: 'var(--mu)', marginTop: 16 }}>
            Démonstration : {DEMO_HINT}
          </p>
        )}
      </div>
    </main>
  );
}
