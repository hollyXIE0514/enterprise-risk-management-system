import { createApp } from 'vue';

// The standalone Vite site and existing deployments use the original API only.
const desk = location.host === '127.0.0.1:8790' && location.pathname === '/';
// Keep separate imports so Vite associates each entry with its own stylesheet.
if (desk) {
  import('./Workspace.vue').then(({ default: page }) => createApp(page).mount('#app'));
} else {
  if (window.parent !== window && window.name.startsWith('riskdesk:research:')) document.documentElement.classList.add('desk-study');
  import('./App.vue').then(({ default: page }) => createApp(page).mount('#app'));
}
