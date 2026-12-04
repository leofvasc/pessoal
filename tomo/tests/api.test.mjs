// Testes de ponta a ponta da API. Exigem o servidor local rodando:
//   npm run banco:local && npm run criar-admin -- --local && npm run dev
// e as variáveis TOMO_URL, TOMO_ADMIN_EMAIL e TOMO_ADMIN_SENHA (ou os valores padrão abaixo).
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.TOMO_URL || 'http://localhost:8788';
const ADMIN = { email: process.env.TOMO_ADMIN_EMAIL || 'admin@teste.com', password: process.env.TOMO_ADMIN_SENHA || 'senha-segura-1' };
const RUN = Date.now().toString(36);

class Client {
  constructor() { this.cookie = ''; this.csrf = ''; }
  async req(method, path, body, opts = {}) {
    const headers = { cookie: this.cookie };
    if (method !== 'GET') {
      headers['content-type'] = opts.contentType || 'application/json';
      if (this.csrf && !opts.noCsrf) headers['x-csrf-token'] = this.csrf;
    }
    const r = await fetch(BASE + '/api' + path, {
      method, headers, body: body === undefined ? undefined : opts.raw ? body : JSON.stringify(body), redirect: 'manual',
    });
    const set = r.headers.get('set-cookie');
    if (set) this.cookie = set.split(';')[0];
    const ct = r.headers.get('content-type') || '';
    const data = ct.includes('json') ? await r.json() : await r.arrayBuffer();
    return { status: r.status, data };
  }
  get(p) { return this.req('GET', p); }
  post(p, b = {}, o) { return this.req('POST', p, b, o); }
  async login(email, password) {
    const r = await this.post('/entrar', { email, password });
    assert.equal(r.status, 200, JSON.stringify(r.data));
    this.csrf = r.data.csrf;
    return r.data.user;
  }
}

const admin = new Client();
const users = {};
const PW = 'senha-de-teste-123';

test('login do administrador e criação dos perfis', async () => {
  const u = await admin.login(ADMIN.email, ADMIN.password);
  assert.equal(u.role, 'admin');
  for (const role of ['editor', 'conferente', 'leitor']) {
    const email = `${role}-${RUN}@teste.com`;
    const r = await admin.post('/usuarios', { name: `${role} ${RUN}`, email, role, password: PW });
    assert.equal(r.status, 200, JSON.stringify(r.data));
    users[role] = new Client();
    await users[role].login(email, PW);
  }
});

test('CSRF: escrita sem o cabeçalho é recusada', async () => {
  const r = await admin.post('/livros', { title: 'x' }, { noCsrf: true });
  assert.equal(r.status, 403);
  assert.equal(r.data.codigo, 'csrf');
  const r2 = await admin.post('/livros', 'title=x', { raw: true, contentType: 'application/x-www-form-urlencoded' });
  assert.equal(r2.status, 415);
});

test('permissões verificadas no servidor', async () => {
  const anon = new Client();
  assert.equal((await anon.get('/livros')).status, 401);
  assert.equal((await users.leitor.get('/livros')).status, 200);
  assert.equal((await users.leitor.post('/livros', { title: 'Proibido' })).status, 403);
  assert.equal((await users.conferente.post('/livros', { title: 'Proibido' })).status, 403);
  assert.equal((await users.editor.get('/usuarios')).status, 403);
  assert.equal((await users.leitor.post('/conferencias', {})).status, 403);
  assert.equal((await users.leitor.post('/mudancas', { name: 'x' })).status, 403);
  assert.equal((await users.conferente.post('/conferencias', {})).status, 200);
  assert.equal((await users.editor.get('/auditoria')).status, 403);
});

const ctx = {};

test('cadastro de livro, exemplar, local e etiqueta', async () => {
  const ed = users.editor;
  let r = await ed.post('/livros', {});
  assert.equal(r.status, 400);
  r = await ed.post('/locais', { name: `Estante A ${RUN}` });
  ctx.locA = r.data.id;
  r = await ed.post('/locais', { name: `Estante B ${RUN}` });
  ctx.locB = r.data.id;
  r = await ed.post('/livros', { title: `Dom Casmurro ${RUN}`, author: 'Machado de Assis', criar_exemplar: true, location_id: ctx.locA });
  assert.equal(r.status, 200);
  ctx.book = r.data.id;
  ctx.copy1 = r.data.exemplar_id;
  r = await ed.post(`/livros/${ctx.book}/exemplares`, { location_id: ctx.locA });
  ctx.copy2 = r.data.id;
  r = await ed.post('/livros', { title: `Memórias Póstumas ${RUN}`, criar_exemplar: true, location_id: ctx.locB });
  ctx.copy3 = r.data.exemplar_id;

  r = await ed.get('/livros?q=' + encodeURIComponent('dom casmurro ' + RUN));
  assert.equal(r.data.livros.length, 1);
  assert.equal(r.data.livros[0].exemplares, 2);

  // Duas cópias da mesma edição têm etiquetas distintas.
  const t1 = await ed.post(`/exemplares/${ctx.copy1}/etiquetas`, {});
  const t2 = await ed.post(`/exemplares/${ctx.copy2}/etiquetas`, {});
  const t3 = await ed.post(`/exemplares/${ctx.copy3}/etiquetas`, {});
  assert.match(t1.data.token, /^[A-Za-z0-9]{10}$/);
  assert.notEqual(t1.data.token, t2.data.token);
  assert.ok(t1.data.url.endsWith('/e/' + t1.data.token));
  ctx.t1 = t1.data; ctx.t2 = t2.data; ctx.t3 = t3.data;
  // Pedir de novo devolve a mesma pendente.
  const again = await ed.post(`/exemplares/${ctx.copy1}/etiquetas`, {});
  assert.equal(again.data.token, t1.data.token);
  assert.equal((await ed.post(`/etiquetas/${t1.data.id}/gravada`, { serial: '04:aa:bb:01' })).status, 200);
  assert.equal((await ed.post(`/etiquetas/${t2.data.id}/gravada`, { serial: '04:aa:bb:02' })).status, 200);
  assert.equal((await ed.post(`/etiquetas/${t1.data.id}/somente-leitura`, {})).status, 200);
});

test('ficha pública: básica sem login, completa com login', async () => {
  const anon = new Client();
  let r = await anon.get('/publico/e/' + ctx.t1.token);
  assert.equal(r.data.estado, 'ok');
  assert.ok(r.data.livro.titulo.startsWith('Dom Casmurro'));
  assert.equal(r.data.exemplar, undefined);
  r = await users.leitor.get('/publico/e/' + ctx.t1.token);
  assert.equal(r.data.exemplar.id, ctx.copy1);
  r = await anon.get('/publico/e/ZZZZZZZZZZ');
  assert.equal(r.data.estado, 'inexistente');
  // Etiqueta pendente é ativada na primeira leitura.
  r = await anon.get('/publico/e/' + ctx.t3.token);
  assert.equal(r.data.estado, 'ok');
});

test('substituição e desativação de etiqueta', async () => {
  const ed = users.editor;
  const nova = await ed.post(`/exemplares/${ctx.copy2}/etiquetas`, {});
  assert.notEqual(nova.data.token, ctx.t2.token);
  await ed.post(`/etiquetas/${nova.data.id}/gravada`, {});
  const anon = new Client();
  let r = await anon.get('/publico/e/' + ctx.t2.token);
  assert.equal(r.data.estado, 'desativada');
  assert.equal(r.data.livro, null);
  ctx.t2 = nova.data;
  r = await ed.get(`/exemplares/${ctx.copy2}`);
  assert.equal(r.data.etiquetas.filter((t) => t.status === 'ativa').length, 1);
  assert.equal(r.data.etiquetas.length, 2);
});

test('sessão de conferência: deduplicação e três grupos', async () => {
  const cf = users.conferente;
  const s = await cf.post('/conferencias', { location_id: ctx.locA });
  const sid = s.data.id;
  let r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'conferencia', id: sid });
  assert.equal(r.data.resultado, 'ok');
  r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'conferencia', id: sid });
  assert.equal(r.data.resultado, 'duplicada');
  r = await cf.post('/leitura', { token: ctx.t3.token, contexto: 'conferencia', id: sid });
  assert.equal(r.data.fora_do_local, true);
  r = await cf.post('/leitura', { token: 'ABCDEFGHJK', contexto: 'conferencia', id: sid });
  assert.equal(r.data.resultado, 'desconhecida');
  // Outro conferente não usa a sessão alheia.
  r = await users.editor.post('/leitura', { token: ctx.t1.token, contexto: 'conferencia', id: sid });
  assert.equal(r.status, 403);
  await cf.post(`/conferencias/${sid}/encerrar`, {});
  r = await cf.get(`/conferencias/${sid}`);
  assert.equal(r.data.lidos.length, 2);
  assert.deepEqual(r.data.faltando.map((c) => c.id), [ctx.copy2]);
  assert.deepEqual(r.data.outro_local.map((c) => c.id), [ctx.copy3]);
  await cf.post(`/conferencias/${sid}/realocar`, { exemplares: [ctx.copy3] });
  r = await cf.get(`/exemplares/${ctx.copy3}`);
  assert.equal(r.data.exemplar.location_id, ctx.locA);
});

test('localizar livro: busca ativa pela sessão contínua e pela ficha', async () => {
  const cf = users.conferente;
  let s = await cf.post('/buscas', { copy_id: ctx.copy2 });
  let r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'busca', id: s.data.id });
  assert.equal(r.data.resultado, 'outro');
  r = await cf.post('/leitura', { token: ctx.t2.token, contexto: 'busca', id: s.data.id });
  assert.equal(r.data.resultado, 'encontrado');
  // Versão do iPhone: a ficha aberta pela etiqueta verifica a busca ativa.
  s = await cf.post('/buscas', { copy_id: ctx.copy3 });
  r = await cf.get('/publico/e/' + ctx.t1.token);
  assert.equal(r.data.busca.encontrado, false);
  r = await cf.get('/publico/e/' + ctx.t3.token);
  assert.equal(r.data.busca.encontrado, true);
  r = await cf.get('/buscas/ativa');
  assert.equal(r.data.id, null);
  r = await cf.get(`/buscas/${s.data.id}`);
  assert.ok(r.data.visto.ultima_leitura);
});

test('inventário de mudança: caixas, versões e relatório', async () => {
  const cf = users.conferente;
  const m = await cf.post('/mudancas', { name: `Mudança ${RUN}` });
  const mid = m.data.id;
  const b1 = (await cf.post(`/mudancas/${mid}/caixas`, {})).data;
  const b2 = (await cf.post(`/mudancas/${mid}/caixas`, {})).data;
  assert.equal(b2.numero, 2);
  // Caixa vazia não fecha.
  assert.equal((await cf.post(`/caixas/${b1.id}/fechar`, {})).status, 409);
  let r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'caixa-encher', id: b1.id });
  assert.equal(r.data.resultado, 'ok');
  r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'caixa-encher', id: b1.id });
  assert.equal(r.data.resultado, 'duplicada');
  r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'caixa-encher', id: b2.id });
  assert.equal(r.data.resultado, 'em_outra_caixa');
  r = await cf.post(`/caixas/${b1.id}/itens`, { copy_id: ctx.copy2 });
  assert.equal(r.data.resultado, 'ok');
  r = await cf.post(`/caixas/${b1.id}/fechar`, {});
  assert.equal(r.data.versao, 1);
  // Caixa fechada não aceita livros; reabrir e mudar a lista aumenta a versão.
  assert.equal((await cf.post(`/caixas/${b1.id}/itens`, { copy_id: ctx.copy3 })).status, 409);
  await cf.post(`/caixas/${b1.id}/reabrir`, {});
  r = await cf.post(`/caixas/${b1.id}/fechar`, {});
  assert.equal(r.data.versao, 1, 'reabrir sem mudar a lista mantém a versão');
  await cf.post(`/caixas/${b1.id}/reabrir`, {});
  await cf.post(`/caixas/${b1.id}/itens/${ctx.copy2}/remover`, {});
  r = await cf.post(`/caixas/${b1.id}/fechar`, {});
  assert.equal(r.data.versao, 2);
  r = await cf.get(`/caixas/${b1.id}`);
  assert.ok(r.data.caixa.link.endsWith('?v=2'));
  r = await cf.get(`/caixas/token/${r.data.caixa.token}`);
  assert.equal(r.data.versao_atual, 2);

  await cf.post(`/caixas/${b2.id}/itens`, { copy_id: ctx.copy2 });
  await cf.post(`/caixas/${b2.id}/fechar`, {});

  // Destino: copy1 conferido na caixa certa; copy3 (não encaixotado) lido na caixa 2.
  r = await cf.post('/leitura', { token: ctx.t1.token, contexto: 'caixa-conferir', id: b1.id });
  assert.equal(r.data.resultado, 'ok');
  assert.equal(r.data.caixa_conferida, true);
  r = await cf.post('/leitura', { token: ctx.t3.token, contexto: 'caixa-conferir', id: b2.id });
  assert.equal(r.data.resultado, 'nao_encaixotado');

  r = await cf.get(`/mudancas/${mid}/relatorio`);
  const ids = (g) => r.data[g].map((x) => x.id);
  assert.ok(!ids('nao_encaixotados').includes(ctx.copy1));
  assert.ok(ids('nao_encaixotados').includes(ctx.copy3));
  assert.deepEqual(ids('nao_conferidos'), [ctx.copy2]);
  assert.deepEqual(ids('caixa_errada'), [ctx.copy3]);

  // Caixa em uso: a ficha da etiqueta oferece a ação de conferir.
  await cf.post('/eu/caixa', { box_id: b2.id, modo: 'conferir' });
  r = await cf.get('/publico/e/' + ctx.t2.token);
  assert.equal(r.data.caixa.numero, 2);
  assert.equal(r.data.caixa.ja_na_caixa, true);
});

test('último administrador não pode ser rebaixado nem desativado', async () => {
  const me = (await admin.get('/eu')).data.user;
  const { data } = await admin.get('/usuarios');
  const admins = data.usuarios.filter((u) => u.role === 'admin' && u.active);
  if (admins.length === 1) {
    const r = await admin.post(`/usuarios/${me.id}`, { role: 'editor' });
    assert.equal(r.status, 409);
    const r2 = await admin.post(`/usuarios/${me.id}`, { active: false });
    assert.equal(r2.status, 409);
  }
});

test('auditoria registra as alterações', async () => {
  const r = await admin.get('/auditoria');
  assert.ok(r.data.registros.some((a) => a.action.includes(`Dom Casmurro ${RUN}`)));
});

test('limite de tentativas de login', async () => {
  const c = new Client();
  const email = `leitor-${RUN}@teste.com`;
  for (let i = 0; i < 5; i++) {
    const r = await c.post('/entrar', { email, password: 'errada-errada' });
    assert.equal(r.status, 401);
  }
  const r = await c.post('/entrar', { email, password: PW });
  assert.equal(r.status, 429);
});

test('capa: envio pelo editor, leitura pública e recusa ao leitor', async () => {
  // JPEG mínimo de 1x1 pixel.
  const jpeg = Buffer.from('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=', 'base64');
  const r0 = await users.leitor.req('POST', `/livros/${ctx.book}/capa`, jpeg, { raw: true, contentType: 'image/jpeg' });
  assert.equal(r0.status, 403);
  const r = await users.editor.req('POST', `/livros/${ctx.book}/capa`, jpeg, { raw: true, contentType: 'image/jpeg' });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const img = await fetch(BASE + r.data.capa);
  assert.equal(img.status, 200);
  assert.equal(img.headers.get('content-type'), 'image/jpeg');
  assert.equal(Buffer.from(await img.arrayBuffer()).length, jpeg.length);
});
