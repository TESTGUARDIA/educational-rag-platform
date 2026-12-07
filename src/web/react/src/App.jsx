import { useState, useEffect } from 'react';
import { useAuth } from './hooks/useAuth';
import Login from './pages/Login';
import Header, { PAGES } from './components/Header';
import Toast from './components/Toast';

// Enseignant
import Upload      from './pages/teacher/Upload';
import Submissions from './pages/teacher/Submissions';
import Students    from './pages/teacher/Students';
import TeacherAccount from './pages/teacher/Account';

// Élève
import StudentEvals   from './pages/student/Evals';
import StudentResults from './pages/student/Results';
import StudentCourses from './pages/student/Courses';
import StudentAccount from './pages/student/Account';

// Administrateur (WEB-02, J2)
import AdminUsers from './pages/admin/Users';

const DEFAULT_PAGE = { teacher: 'upload', student: 'evals', admin: 'users' };
const TITLES = Object.fromEntries(Object.values(PAGES).flat().map(p => [p.id, p.label]));

export default function App() {
  const { me, login, logout, loading, error, notice, restoring } = useAuth();
  const [page, setPage] = useState('');
  const role = me?.role;

  // Après connexion (ou restauration de session), page par défaut selon le rôle
  useEffect(() => { if (role) setPage(DEFAULT_PAGE[role] || ''); }, [role]);

  // Titre de l'onglet propre à chaque vue (WCAG 2.4.2)
  useEffect(() => {
    document.title = me && TITLES[page] ? `${TITLES[page]} · TestGuard AI` : 'Connexion · TestGuard AI';
  }, [me, page]);

  if (restoring) {
    return <p className="boot" role="status">Chargement de votre session…</p>;
  }

  if (!me) {
    return (
      <>
        <Login onLogin={login} loading={loading} error={error} notice={notice} />
        <Toast />
      </>
    );
  }

  function renderPage() {
    if (role === 'admin') return <AdminUsers me={me} />;
    if (role === 'teacher') {
      switch (page) {
        case 'subs':     return <Submissions />;
        case 'students': return <Students />;
        case 'account':  return <TeacherAccount me={me} />;
        default:         return <Upload />;
      }
    }
    switch (page) {
      case 'results': return <StudentResults />;
      case 'courses': return <StudentCourses />;
      case 'account': return <StudentAccount me={me} />;
      default:        return <StudentEvals />;
    }
  }

  return (
    <>
      <Header me={me} page={page} setPage={setPage} onLogout={logout} />
      <main id="main-content" tabIndex={-1} className="main">
        {renderPage()}
      </main>
      <Toast />
    </>
  );
}
