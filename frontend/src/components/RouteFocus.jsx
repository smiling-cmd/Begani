import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';

/**
 * Keyboard and screen-reader help for a single-page app:
 * a "Skip to main content" link, and on every page change focus moves to the new page's main area
 * (otherwise focus stays on the old link and nothing is announced). The tab title follows the page heading.
 */
export default function RouteFocus() {
  const { pathname } = useLocation();
  const first = useRef(true);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const main = document.querySelector('main');
      if (!main) return;
      main.id = 'main-content';
      main.setAttribute('tabindex', '-1');
      const heading = document.querySelector('h1');
      document.title = heading?.textContent?.trim() ? `${heading.textContent.trim()} — Begani` : 'Begani — Share the load.';
      if (first.current) { first.current = false; return; }
      main.focus({ preventScroll: true });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [pathname]);

  return <a className="skip-link" href="#main-content" onClick={(event) => {
    const main = document.querySelector('main');
    if (main) { event.preventDefault(); main.focus(); main.scrollIntoView(); }
  }}>Skip to main content</a>;
}
