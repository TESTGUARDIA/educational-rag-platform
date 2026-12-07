import { useState, useEffect, useRef } from 'react';
import { registerToast } from '../utils/toast';

// Notification annoncée aux lecteurs d'écran sans déplacer le focus (WCAG 4.1.3)
export default function Toast() {
  const [msg, setMsg]         = useState('');
  const [visible, setVisible] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    registerToast((m) => {
      setMsg(m);
      setVisible(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setVisible(false), 4000);
    });
    return () => clearTimeout(timer.current);
  }, []);

  return <div className={`toast${visible ? ' show' : ''}`} role="status" aria-live="polite">{msg}</div>;
}
