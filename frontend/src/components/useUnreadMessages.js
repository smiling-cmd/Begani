import { useContext, useEffect, useSyncExternalStore } from 'react';
import api from '../api';
import { AuthContext } from '../context/AuthContext';

// One shared count for the sidebar, the phone tab bar and the chat list, so the
// app asks the server once per interval no matter how many places show the dot.
const POLL_MS = 30000;
let state = { total: 0, threads: {} };
const listeners = new Set();
let timer = null;

const publish = (next) => {
  state = next;
  listeners.forEach((listener) => listener());
};

export async function refreshUnread() {
  try {
    const { data } = await api.get('/api/messaging/unread/');
    publish({ total: data.total || 0, threads: data.threads || {} });
  } catch {
    // keep showing the last known count; the next poll will try again
  }
}

const start = () => {
  void refreshUnread();
  timer = window.setInterval(() => { if (!document.hidden) void refreshUnread(); }, POLL_MS);
  window.addEventListener('focus', refreshUnread);
};

const stop = () => {
  window.clearInterval(timer);
  window.removeEventListener('focus', refreshUnread);
  timer = null;
};

const subscribe = (listener) => {
  listeners.add(listener);
  if (listeners.size === 1) start();
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) stop();
  };
};

export default function useUnreadMessages() {
  const { user } = useContext(AuthContext);
  const snapshot = useSyncExternalStore(subscribe, () => state);
  const signedIn = Boolean(user);
  useEffect(() => {
    if (!signedIn) publish({ total: 0, threads: {} });
  }, [signedIn]);
  return signedIn ? snapshot : { total: 0, threads: {} };
}

export const markThreadRead = async (threadId) => {
  try {
    await api.post(`/api/messaging/${threadId}/read/`);
  } catch {
    return;
  }
  void refreshUnread();
};
