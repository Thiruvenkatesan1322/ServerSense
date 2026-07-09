/**
 * ServerSense unified theme manager.
 * 3 states: auto (follow OS) | light | dark
 * Loads from localStorage for instant boot, syncs with server for logged-in users.
 *
 * Usage in HTML <head> (BEFORE styles, to prevent flash):
 *   <script src="/static/js/theme.js"></script>
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'serversense_theme';
  const VALID = ['auto', 'light', 'dark'];

  function getStored() {
    try {
      const v = localStorage.getItem(STORAGE_KEY);
      return VALID.includes(v) ? v : 'auto';
    } catch (e) { return 'auto'; }
  }

  function applyTheme(mode) {
    const root = document.documentElement;
    let isLight;
    if (mode === 'light') isLight = true;
    else if (mode === 'dark') isLight = false;
    else isLight = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;

    if (isLight) root.classList.add('light');
    else root.classList.remove('light');

    root.dataset.themeMode = mode;
  }

  // Apply immediately on script load (must run before <body>)
  applyTheme(getStored());

  // Listen to OS preference changes when in auto
  if (window.matchMedia) {
    window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => {
      if (getStored() === 'auto') applyTheme('auto');
    });
  }

  // Public API
  window.ServerSenseTheme = {
    get() { return getStored(); },
    set(mode, syncServer) {
      if (!VALID.includes(mode)) mode = 'auto';
      try { localStorage.setItem(STORAGE_KEY, mode); } catch (e) {}
      applyTheme(mode);
      if (syncServer !== false) {
        // Best-effort sync with server (logged-in users only)
        try {
          const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
          fetch('/api/preferences/update/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: JSON.stringify({ theme: mode }),
            credentials: 'same-origin',
          }).catch(() => {});
        } catch (e) {}
      }
    },
    cycle() {
      // auto → light → dark → auto
      const order = ['auto', 'light', 'dark'];
      const idx = order.indexOf(getStored());
      const next = order[(idx + 1) % order.length];
      this.set(next);
      return next;
    },
    icon(mode) {
      mode = mode || getStored();
      if (mode === 'auto') return '🖥️';
      if (mode === 'light') return '☀️';
      return '🌙';
    },
    label(mode) {
      mode = mode || getStored();
      return ({ auto: 'System', light: 'Light', dark: 'Dark' })[mode] || 'System';
    },
  };

  // On load, fetch server preference for logged-in users (if it differs, apply)
  document.addEventListener('DOMContentLoaded', () => {
    fetch('/api/preferences/', { credentials: 'same-origin' })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (!data || !data.theme) return;
        if (data.theme !== getStored()) {
          // Server preference wins for logged-in users
          try { localStorage.setItem(STORAGE_KEY, data.theme); } catch (e) {}
          applyTheme(data.theme);
          // Update any visible theme buttons
          document.querySelectorAll('[data-theme-toggle]').forEach(btn => {
            btn.textContent = window.ServerSenseTheme.icon();
            btn.title = 'Theme: ' + window.ServerSenseTheme.label();
          });
        }
      })
      .catch(() => {});
  });
})();
