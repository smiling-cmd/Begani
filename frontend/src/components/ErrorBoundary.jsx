import { Component } from 'react';
import { RefreshCw } from 'lucide-react';

// Catches a crash (or a page file that could not be downloaded, which happens
// after an update or on a bad connection) and shows a calm way out instead of a white screen.
export default class ErrorBoundary extends Component {
  state = { failed: false, offline: false };

  static getDerivedStateFromError(error) {
    const text = String(error?.message || '');
    const chunk = /dynamically imported module|Importing a module script failed|Loading chunk|Failed to fetch/i.test(text);
    return { failed: true, offline: chunk };
  }

  componentDidCatch(error) {
    console.error('Page crashed', error);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="app-error" role="alert">
        <h1>{this.state.offline ? 'This page could not load' : 'Something went wrong'}</h1>
        <p>
          {this.state.offline
            ? 'Check your internet connection, or the app may have just been updated. Reloading usually fixes it.'
            : 'Sorry about that. Reloading usually fixes it, and nothing you saved has been lost.'}
        </p>
        <button type="button" className="button" onClick={() => window.location.reload()}>
          <RefreshCw size={16} aria-hidden="true" /> Reload
        </button>
        <a className="app-error-home" href="/">Go to the start page</a>
      </main>
    );
  }
}
