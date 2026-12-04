// Navegação entre telas, sem importar app.js (evita dependência circular).
export const go = (to, opts) => window.tomoNavigate(to, opts);
