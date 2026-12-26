// The shared Tempest theme, drawn with the web adapter of the tempest-themes package.
// Used only when "Tempest theme" is chosen; Track works the same without TempestHome.

import { call } from './api.js';
import { screen } from './phone.js';

let active = false;
let art = true;

/** Switch the Tempest theme on or off. showArt: draw the theme's background art. */
export async function tempestLook(on, showArt) {
  const host = document.getElementById('motif');
  const root = document.documentElement;
  active = on;
  art = showArt;
  if (!on) {
    host.replaceChildren();
    host.hidden = true;
    root.style.removeProperty('color-scheme'); // the adapter sets it; Light needs its own again
    return;
  }
  try {
    const current = await call('theme_current');
    if (!active) return; // switched off while loading
    const result = window.TempestTheme.apply(current.theme, { motifSvg: art ? current.motif : null, motifHost: host });
    if (result.problems.length) console.warn('Theme problems', result.problems);
    host.hidden = !art;
  } catch (problem) {
    console.warn(problem);
  }
}

// Python calls this when the shared theme settings changed, in Track or in any other Tempest app.
window.tempestThemeChanged = () => { if (active) tempestLook(true, art).then(screen); };
