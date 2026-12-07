import { useEffect, useId, useRef } from 'react';

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Fenêtre modale accessible (WCAG 2.1.2, 2.4.3, 4.1.2) :
 * nom accessible (titre relié), Échap ferme, focus maintenu dans la fenêtre,
 * focus rendu à l'élément d'origine à la fermeture.
 * role="alertdialog" pour les confirmations destructives.
 */
export default function Modal({ open, onClose, title, subtitle, children, actions, role = 'dialog', initialFocus }) {
  const titleId = useId();
  const descId = useId();
  const box = useRef(null);
  const opener = useRef(null);

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    const node = box.current;
    // Premier élément ciblé : celui demandé, sinon le premier champ, sinon la fenêtre elle-même
    const first = (initialFocus && node.querySelector(initialFocus))
      || node.querySelector('input, select, textarea')
      || node.querySelector(FOCUSABLE);
    (first || node).focus();

    function onKey(e) {
      if (e.key === 'Escape') { e.stopPropagation(); onClose(); return; }
      if (e.key !== 'Tab') return;
      const items = [...node.querySelectorAll(FOCUSABLE)].filter(el => el.offsetParent !== null);
      if (!items.length) { e.preventDefault(); return; }
      const a = items[0], z = items[items.length - 1];
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
      else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
    }
    node.addEventListener('keydown', onKey);
    return () => {
      node.removeEventListener('keydown', onKey);
      if (opener.current && opener.current.focus) opener.current.focus();
    };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null;
  return (
    <div className="modal-overlay" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="modal" role={role} aria-modal="true" ref={box} tabIndex={-1}
        aria-labelledby={title ? titleId : undefined} aria-describedby={subtitle ? descId : undefined}>
        <button type="button" className="modal-close" onClick={onClose} aria-label="Fermer la fenêtre">✕</button>
        {title    && <h2 className="modal-title" id={titleId}>{title}</h2>}
        {subtitle && <p className="modal-subtitle" id={descId}>{subtitle}</p>}
        {children}
        {actions  && <div className="modal-actions">{actions}</div>}
      </div>
    </div>
  );
}
