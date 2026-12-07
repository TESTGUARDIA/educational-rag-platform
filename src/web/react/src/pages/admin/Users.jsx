import { useState, useEffect, useMemo } from 'react';
import { apiFetch } from '../../utils/api';
import { toast } from '../../utils/toast';
import Modal from '../../components/Modal';

const ROLES = [
  { id: 'teacher', label: 'Enseignant' },
  { id: 'student', label: 'Élève' },
  { id: 'admin',   label: 'Administrateur' },
];
const roleLabel = id => ROLES.find(r => r.id === id)?.label || id;
const VIDE = { nom: '', email: '', mot_de_passe: '', role: 'student' };

// Espace administrateur (WEB-02) : comptes et rôles, suppression des données (ENF-02, ENF-13)
export default function AdminUsers({ me }) {
  const [users, setUsers]     = useState(null);
  const [err, setErr]         = useState('');
  const [q, setQ]             = useState('');
  const [filtre, setFiltre]   = useState('');
  const [form, setForm]       = useState(VIDE);
  const [formErr, setFormErr] = useState('');
  const [busy, setBusy]       = useState(false);
  const [pending, setPending] = useState({});   // id → rôle choisi, en attente de « Appliquer »
  const [toDelete, setToDelete] = useState(null);

  async function charger() {
    try { setUsers(await apiFetch('GET', '/admin/utilisateurs')); setErr(''); }
    catch (e) { setErr(e.detail || 'Impossible de charger les comptes.'); setUsers([]); }
  }
  useEffect(() => { charger(); }, []);

  const visibles = useMemo(() => (users || []).filter(u =>
    (!filtre || u.role === filtre) &&
    (!q || `${u.nom} ${u.email}`.toLowerCase().includes(q.trim().toLowerCase()))
  ), [users, q, filtre]);

  async function creer(e) {
    e.preventDefault();
    setFormErr('');
    if (form.mot_de_passe.length < 8) { setFormErr('Le mot de passe doit contenir au moins 8 caractères.'); return; }
    setBusy(true);
    try {
      const u = await apiFetch('POST', '/admin/utilisateurs', form);
      toast(`Compte créé : ${u.nom} (${roleLabel(u.role)})`);
      setForm(VIDE);
      charger();
    } catch (e2) {
      setFormErr(e2.detail || 'Création impossible.');
    } finally { setBusy(false); }
  }

  async function appliquerRole(u) {
    const role = pending[u.id];
    try {
      await apiFetch('PATCH', `/admin/utilisateurs/${u.id}/role`, { role });
      toast(`${u.nom} est maintenant ${roleLabel(role).toLowerCase()}`);
      setPending(p => { const c = { ...p }; delete c[u.id]; return c; });
      charger();
    } catch (e) { toast(e.detail || 'Changement de rôle impossible'); }
  }

  async function supprimer() {
    const u = toDelete;
    try {
      const r = await apiFetch('DELETE', `/admin/utilisateurs/${u.id}/donnees`);
      const n = r?.supprime?.soumissions || 0;
      toast(`Compte de ${u.nom} supprimé${n ? ` avec ${n} copie(s)` : ''}`);
      setToDelete(null);
      charger();
    } catch (e) { setToDelete(null); toast(e.detail || 'Suppression impossible'); }
  }

  return (
    <div className="page-enter">
      <h1 style={{ fontSize: 26, marginBottom: 4 }}>Utilisateurs</h1>
      <p style={{ color: 'var(--mu)', fontSize: 14, marginBottom: 22 }}>
        Créez les comptes, attribuez les rôles et supprimez les données à la demande des personnes concernées.
      </p>

      <section className="card" aria-labelledby="t-creer" style={{ marginBottom: 20 }}>
        <h2 id="t-creer" className="card-title">Nouveau compte</h2>
        <form onSubmit={creer}>
          <div className="form-row">
            <div className="fg">
              <label htmlFor="a-nom">Nom complet</label>
              <input id="a-nom" value={form.nom} required autoComplete="off"
                onChange={e => setForm({ ...form, nom: e.target.value })} />
            </div>
            <div className="fg">
              <label htmlFor="a-email">Adresse e-mail</label>
              <input id="a-email" type="email" value={form.email} required autoComplete="off"
                onChange={e => setForm({ ...form, email: e.target.value })} />
            </div>
          </div>
          <div className="form-row">
            <div className="fg">
              <label htmlFor="a-mdp">Mot de passe provisoire</label>
              <input id="a-mdp" type="password" value={form.mot_de_passe} required minLength={8} autoComplete="new-password"
                aria-describedby="a-mdp-aide" onChange={e => setForm({ ...form, mot_de_passe: e.target.value })} />
              <small id="a-mdp-aide" className="aide">8 caractères au minimum.</small>
            </div>
            <div className="fg">
              <label htmlFor="a-role">Rôle</label>
              <select id="a-role" value={form.role} onChange={e => setForm({ ...form, role: e.target.value })}>
                {ROLES.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
              </select>
            </div>
          </div>
          {formErr && <p className="msg msg-err" role="alert">{formErr}</p>}
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? 'Création…' : 'Créer le compte'}</button>
        </form>
      </section>

      <section className="card" aria-labelledby="t-liste">
        <div className="liste-tete">
          <h2 id="t-liste" className="card-title" style={{ marginBottom: 0 }}>
            Comptes {users && <span className="compte">({visibles.length} sur {users.length})</span>}
          </h2>
          <div className="liste-filtres">
            <label className="sr-only" htmlFor="a-q">Rechercher un compte</label>
            <input id="a-q" type="search" placeholder="Rechercher un nom ou une adresse" value={q} onChange={e => setQ(e.target.value)} />
            <label className="sr-only" htmlFor="a-f">Filtrer par rôle</label>
            <select id="a-f" value={filtre} onChange={e => setFiltre(e.target.value)}>
              <option value="">Tous les rôles</option>
              {ROLES.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </div>
        </div>

        {err && <p className="msg msg-err" role="alert">{err}</p>}
        {users === null ? <p role="status" style={{ color: 'var(--mu)' }}>Chargement…</p> : (
          <div className="table-wrap">
            <table>
              <caption className="sr-only">Comptes utilisateurs</caption>
              <thead>
                <tr><th scope="col">Nom</th><th scope="col">Adresse e-mail</th><th scope="col">Rôle</th><th scope="col">Créé le</th><th scope="col"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {visibles.length === 0 ? (
                  <tr><td colSpan={5} style={{ textAlign: 'center', color: 'var(--mu)' }}>Aucun compte ne correspond.</td></tr>
                ) : visibles.map(u => {
                  const soi = u.id === me?.id;
                  const choisi = pending[u.id] ?? u.role;
                  return (
                    <tr key={u.id}>
                      <th scope="row" style={{ fontWeight: 600 }}>{u.nom}{soi && <span className="badge badge-gray" style={{ marginLeft: 8 }}>vous</span>}</th>
                      <td>{u.email}</td>
                      <td>
                        <div className="role-cell">
                          <label className="sr-only" htmlFor={`r-${u.id}`}>Rôle de {u.nom}</label>
                          <select id={`r-${u.id}`} value={choisi} disabled={soi}
                            onChange={e => setPending(p => ({ ...p, [u.id]: e.target.value }))}>
                            {ROLES.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
                          </select>
                          {choisi !== u.role && (
                            <button type="button" className="btn btn-primary btn-sm" onClick={() => appliquerRole(u)}
                              aria-label={`Appliquer le rôle ${roleLabel(choisi)} à ${u.nom}`}>Appliquer</button>
                          )}
                        </div>
                      </td>
                      <td>{u.date_creation?.slice(0, 10) || '—'}</td>
                      <td style={{ textAlign: 'right' }}>
                        {!soi && (
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(u)}
                            aria-label={`Supprimer le compte de ${u.nom}`}>Supprimer</button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <Modal open={!!toDelete} onClose={() => setToDelete(null)} role="alertdialog"
        title={toDelete ? `Supprimer le compte de ${toDelete.nom} ?` : ''}
        subtitle="Le compte et toutes ses copies (réponses, corrections, analyses) seront effacés définitivement."
        initialFocus=".btn-secondary"
        actions={<>
          <button type="button" className="btn btn-secondary" onClick={() => setToDelete(null)}>Annuler</button>
          <button type="button" className="btn btn-dark" onClick={supprimer}>Supprimer définitivement</button>
        </>}
      />
    </div>
  );
}
