// Starts the page: which view shows, and the back end both views use. `backend.js` is
// backend_desktop.js in the app and backend_web.js on the website.

import {connect} from './backend.js';
import {startLab} from './lab.js';
import {startScreen} from './screen.js';

const status = document.getElementById('status');
export const say = (text, error = false) => {
  status.textContent = text;
  status.classList.toggle('error', error);
};

const views = {
  screen: {start: startScreen, view: null},
  lab: {start: startLab, view: null},
};

const backend = connect(say);

function show() {
  const name = location.hash === '#lab' ? 'lab' : 'screen';
  for (const [key, entry] of Object.entries(views)) {
    const active = key === name;
    document.getElementById(key).hidden = !active;
    const link = document.getElementById(`nav-${key}`);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
    if (active && !entry.view) entry.view = entry.start(backend, say);
    entry.view?.setActive(active);
  }
}
window.addEventListener('hashchange', show);
show();
