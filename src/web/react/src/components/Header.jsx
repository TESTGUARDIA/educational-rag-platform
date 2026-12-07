import { useState, useEffect } from 'react';
import Logo from './Logo';

export const PAGES = {
  teacher: [
    { id: 'upload',   label: 'Cours et évaluations' },
    { id: 'subs',     label: 'Copies' },
    { id: 'students', label: 'Élèves' },
    { id: 'account',  label: 'Compte' },
  ],
  student: [
    { id: 'evals',    label: 'Évaluations' },
    { id: 'results',  label: 'Résultats' },
    { id: 'courses',  label: 'Cours' },
    { id: 'account',  label: 'Compte' },
  ],
  admin: [
    { id: 'users',    label: 'Utilisateurs' },
  ],
};
const ROLE_LABEL = { teacher: 'Enseignant', student: 'Élève', admin: 'Administrateur' };

export default function Header({ me, page, setPage, onLogout }) {
  const pages = PAGES[me?.role] || [];
  const [menuOpen, setMenuOpen] = useState(false);
  const initials = (me?.nom || '').split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase();

  // Le menu mobile se referme quand on change de page
  useEffect(() => { setMenuOpen(false); }, [page]);

  return (
    <header className="hdr">
      <a href="#main-content" className="skip-link">Aller au contenu principal</a>
      <div className="hdr-in">
        <Logo size={24} />
        <button type="button" className="btn btn-secondary btn-sm hdr-menu"
          aria-expanded={menuOpen} aria-controls="nav-principale" onClick={() => setMenuOpen(o => !o)}>
          Menu
        </button>
        {/* Un seul style d'onglet actif pour tous les rôles (R-01) ; menu replié sous 768 px (R-05) */}
        <nav id="nav-principale" className={`hdr-nav${menuOpen ? ' open' : ''}`} aria-label="Navigation principale">
          {pages.map(p => (
            <button key={p.id} type="button" className="hdr-tab" onClick={() => setPage(p.id)}
              aria-current={page === p.id ? 'page' : undefined}>
              {p.label}
            </button>
          ))}
        </nav>
        <div className="hdr-user">
          <span className="hdr-name">{me?.nom}<small>{ROLE_LABEL[me?.role]}</small></span>
          <div aria-hidden="true" className="hdr-avatar">{initials}</div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onLogout}>Déconnexion</button>
        </div>
      </div>
    </header>
  );
}
