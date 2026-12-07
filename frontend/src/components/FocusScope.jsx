import { useEffect, useRef } from 'react';

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Wrap a dialog so keyboard and screen-reader users are not lost:
 * focus moves into it, Tab stays inside, Escape can close it, and focus returns to the opener afterwards.
 */
export default function FocusScope({ children, onEscape }) {
  const ref = useRef(null);
  const escapeRef = useRef(onEscape);
  useEffect(() => { escapeRef.current = onEscape; });

  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const opener = document.activeElement;
    const items = () => [...node.querySelectorAll(FOCUSABLE)].filter((el) => el.getClientRects().length > 0);

    if (!node.contains(document.activeElement)) {
      const list = items();
      const target = node.querySelector('[data-autofocus]') || list.find((el) => !el.classList.contains('dialog-close') && !/close/i.test(el.getAttribute('aria-label') || '')) || list[0];
      target?.focus({ preventScroll: true });
    }

    const onKeyDown = (event) => {
      if (event.key === 'Escape' && escapeRef.current) {
        event.stopPropagation();
        escapeRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const list = items();
      if (!list.length) return;
      const first = list[0];
      const last = list[list.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    node.addEventListener('keydown', onKeyDown);
    return () => {
      node.removeEventListener('keydown', onKeyDown);
      if (opener instanceof HTMLElement && document.contains(opener)) opener.focus({ preventScroll: true });
    };
  }, []);

  return <div ref={ref} style={{ display: 'contents' }}>{children}</div>;
}
