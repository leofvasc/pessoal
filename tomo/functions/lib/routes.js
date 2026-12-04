// Mapa de rotas da API. "role" é o perfil mínimo; os perfis são cumulativos
// (leitor < conferente < editor < admin). "publico" dispensa login.
import * as U from './handlers/users.js';
import * as B from './handlers/books.js';
import * as T from './handlers/tags.js';
import * as C from './handlers/checks.js';
import * as M from './handlers/moves.js';

export const routes = [
  // Sessão e conta
  { method: 'POST', path: '/entrar', role: 'publico', handler: U.login, noCsrf: true },
  { method: 'POST', path: '/sair', role: 'publico', handler: U.logout, noCsrf: true },
  { method: 'GET', path: '/eu', role: 'publico', handler: U.me },
  { method: 'POST', path: '/eu/senha', role: 'leitor', handler: U.changeOwnPassword },
  { method: 'POST', path: '/eu/tour', role: 'leitor', handler: U.saveTour },
  { method: 'POST', path: '/eu/caixa', role: 'conferente', handler: M.setActiveBox },

  // Usuários e auditoria
  { method: 'GET', path: '/usuarios', role: 'admin', handler: U.listUsers },
  { method: 'POST', path: '/usuarios', role: 'admin', handler: U.createUser },
  { method: 'POST', path: '/usuarios/:id', role: 'admin', handler: U.updateUser },
  { method: 'POST', path: '/usuarios/:id/senha', role: 'admin', handler: U.resetPassword },
  { method: 'GET', path: '/auditoria', role: 'admin', handler: U.listAudit },

  // Acervo
  { method: 'GET', path: '/livros', role: 'leitor', handler: B.listBooks },
  { method: 'POST', path: '/livros', role: 'editor', handler: B.createBook },
  { method: 'GET', path: '/livros/:id', role: 'leitor', handler: B.getBook },
  { method: 'POST', path: '/livros/:id', role: 'editor', handler: B.updateBook },
  { method: 'POST', path: '/livros/:id/excluir', role: 'editor', handler: B.deleteBook },
  { method: 'POST', path: '/livros/:id/capa', role: 'editor', handler: B.uploadCover, binary: true },
  { method: 'POST', path: '/livros/:id/capa/remover', role: 'editor', handler: B.removeCover },
  { method: 'POST', path: '/livros/:id/exemplares', role: 'editor', handler: B.createCopy },
  { method: 'GET', path: '/capas/:id', role: 'publico', handler: B.getCover },
  { method: 'GET', path: '/exemplares', role: 'leitor', handler: B.searchCopies },
  { method: 'GET', path: '/exemplares/:id', role: 'leitor', handler: B.getCopy },
  { method: 'POST', path: '/exemplares/:id', role: 'editor', handler: B.updateCopy },
  { method: 'GET', path: '/locais', role: 'leitor', handler: B.listLocations },
  { method: 'POST', path: '/locais', role: 'editor', handler: B.createLocation },
  { method: 'POST', path: '/locais/:id', role: 'editor', handler: B.updateLocation },

  // Etiquetas e leituras
  { method: 'POST', path: '/exemplares/:id/etiquetas', role: 'editor', handler: T.createTag },
  { method: 'POST', path: '/etiquetas/:id/gravada', role: 'editor', handler: T.confirmWritten },
  { method: 'POST', path: '/etiquetas/:id/somente-leitura', role: 'editor', handler: T.markReadOnly },
  { method: 'POST', path: '/etiquetas/:id/desativar', role: 'editor', handler: T.deactivateTag },
  { method: 'GET', path: '/publico/e/:token', role: 'publico', handler: T.publicTag },
  { method: 'POST', path: '/leitura', role: 'conferente', handler: T.scan },

  // Conferência
  { method: 'GET', path: '/conferencias', role: 'conferente', handler: C.listSessions },
  { method: 'POST', path: '/conferencias', role: 'conferente', handler: C.createSession },
  { method: 'GET', path: '/conferencias/:id', role: 'conferente', handler: C.getSession },
  { method: 'POST', path: '/conferencias/:id/encerrar', role: 'conferente', handler: C.finishSession },
  { method: 'POST', path: '/conferencias/:id/realocar', role: 'conferente', handler: C.relocate },

  // Localizar livro
  { method: 'POST', path: '/buscas', role: 'conferente', handler: C.createSearch },
  { method: 'GET', path: '/buscas/ativa', role: 'conferente', handler: C.activeSearch },
  { method: 'GET', path: '/buscas/:id', role: 'conferente', handler: C.getSearch },
  { method: 'POST', path: '/buscas/:id/encerrar', role: 'conferente', handler: C.closeSearch },

  // Inventário de mudança
  { method: 'GET', path: '/mudancas', role: 'leitor', handler: M.listMoves },
  { method: 'POST', path: '/mudancas', role: 'conferente', handler: M.createMove },
  { method: 'GET', path: '/mudancas/:id', role: 'leitor', handler: M.getMove },
  { method: 'POST', path: '/mudancas/:id/concluir', role: 'conferente', handler: M.finishMove },
  { method: 'GET', path: '/mudancas/:id/relatorio', role: 'leitor', handler: M.moveReport },
  { method: 'POST', path: '/mudancas/:id/caixas', role: 'conferente', handler: M.createBox },
  { method: 'GET', path: '/caixas/token/:token', role: 'leitor', handler: M.boxByToken },
  { method: 'GET', path: '/caixas/:id', role: 'leitor', handler: M.getBox },
  { method: 'POST', path: '/caixas/:id/fechar', role: 'conferente', handler: M.closeBox },
  { method: 'POST', path: '/caixas/:id/reabrir', role: 'conferente', handler: M.reopenBox },
  { method: 'POST', path: '/caixas/:id/receber', role: 'conferente', handler: M.receiveBox },
  { method: 'POST', path: '/caixas/:id/itens', role: 'conferente', handler: M.addItem },
  { method: 'POST', path: '/caixas/:id/itens/:copyId/remover', role: 'conferente', handler: M.removeItem },
  { method: 'POST', path: '/caixas/:id/conferir', role: 'conferente', handler: M.checkItem },
];
