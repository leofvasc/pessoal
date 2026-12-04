// Cria o primeiro administrador do Tomo.
// Uso: npm run criar-admin            (banco na Cloudflare)
//      npm run criar-admin -- --local (banco local de desenvolvimento)
import { createInterface } from 'node:readline/promises';
import { execFileSync } from 'node:child_process';
import { writeFileSync, unlinkSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { hashPassword } from '../functions/lib/auth.js';

const local = process.argv.includes('--local');
const rl = createInterface({ input: process.stdin, terminal: false });
const lines = rl[Symbol.asyncIterator]();
async function ask(question) {
  process.stdout.write(question);
  const { value } = await lines.next();
  return value ?? '';
}
const name = (await ask('Nome do administrador: ')).trim();
const email = (await ask('E-mail: ')).trim().toLowerCase();
const password = await ask('Senha (mínimo de 10 caracteres): ');
rl.close();
console.log('');

if (!name || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { console.error('Nome ou e-mail inválido.'); process.exit(1); }
if (password.length < 10) { console.error('A senha precisa ter pelo menos 10 caracteres.'); process.exit(1); }

const q = (s) => "'" + s.replace(/'/g, "''") + "'";
const hash = await hashPassword(password, 30000);
const sql = `INSERT INTO users (name, email, password_hash, role) VALUES (${q(name)}, ${q(email)}, ${q(hash)}, 'admin');\n`;
const dir = mkdtempSync(join(tmpdir(), 'tomo-'));
const file = join(dir, 'admin.sql');
writeFileSync(file, sql);
try {
  execFileSync('npx', ['wrangler', 'd1', 'execute', 'tomo-db', local ? '--local' : '--remote', '--file', file], { stdio: 'inherit' });
  console.log(`\nAdministrador ${email} criado${local ? ' no banco local' : ''}.`);
} finally {
  unlinkSync(file);
}
