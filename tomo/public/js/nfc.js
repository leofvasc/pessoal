// Web NFC (Chrome para Android) e sinais de confirmação (vibração e som).

export const nfcSupported = typeof window !== 'undefined' && 'NDEFReader' in window;
export const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

export const MULTI_TAG_MSG = 'Nenhuma etiqueta lida ou mais de uma etiqueta no alcance. Aproxime o celular de um só livro.';

// Extrai o token de um link do Tomo (/e/TOKEN).
export function tokenFromUrl(url) {
  const m = /\/e\/([A-Za-z0-9]{10})(?:[/?#]|$)/.exec(url || '');
  return m ? m[1] : null;
}

function decodeRecords(message) {
  const urls = [];
  for (const rec of message.records || []) {
    try {
      if (rec.recordType === 'url' || rec.recordType === 'absolute-url') {
        urls.push(new TextDecoder().decode(rec.data));
      } else if (rec.recordType === 'text') {
        urls.push(new TextDecoder(rec.encoding || 'utf-8').decode(rec.data));
      }
    } catch { /* registro ilegível */ }
  }
  return urls.filter((u) => u && u.trim());
}

function explain(err) {
  if (!err) return 'Falha na leitura NFC.';
  if (err.name === 'NotAllowedError') return 'O acesso ao NFC foi negado. Permita o NFC para este site nas configurações do Chrome.';
  if (err.name === 'NotSupportedError') return 'O NFC está desligado ou não existe neste aparelho. Ative o NFC nas configurações do Android.';
  if (err.name === 'AbortError') return null;
  if (err.name === 'NetworkError') return 'A etiqueta se afastou antes do fim. Mantenha o celular encostado e tente de novo.';
  return err.message || 'Falha na leitura NFC.';
}

// Leitura contínua. onTag recebe { token, serial, urls }.
// Devolve uma função para encerrar a leitura.
export async function startScan({ onTag, onError }) {
  const reader = new NDEFReader();
  const ctrl = new AbortController();
  reader.addEventListener('reading', (ev) => {
    const urls = decodeRecords(ev.message);
    const token = urls.map(tokenFromUrl).find(Boolean) || null;
    onTag({ token, serial: ev.serialNumber || null, urls });
  });
  reader.addEventListener('readingerror', () => onError(MULTI_TAG_MSG));
  try {
    await reader.scan({ signal: ctrl.signal });
  } catch (err) {
    const msg = explain(err);
    if (msg) throw new Error(msg);
  }
  return () => ctrl.abort();
}

// Grava o link na próxima etiqueta aproximada. Primeiro lê a etiqueta, para obter o
// número de série e avisar se ela já contém outro link; depois grava.
export function writeTag(url, { onFound, confirmOverwrite } = {}) {
  return new Promise((resolve, reject) => {
    const reader = new NDEFReader();
    const ctrl = new AbortController();
    let busy = false;
    const finish = (fn, v) => { ctrl.abort(); fn(v); };
    reader.addEventListener('reading', async (ev) => {
      if (busy) return;
      busy = true;
      const existing = decodeRecords(ev.message);
      if (onFound) onFound();
      try {
        if (existing.length && !existing.includes(url) && confirmOverwrite) {
          const ok = await confirmOverwrite(existing);
          if (!ok) return finish(reject, new Error('Gravação cancelada.'));
        }
        await reader.write({ records: [{ recordType: 'url', data: url }] }, { overwrite: true });
        finish(resolve, { serial: ev.serialNumber || null });
      } catch (err) {
        const msg = err && err.name === 'NotAllowedError'
          ? 'A etiqueta está protegida contra gravação (somente leitura) ou o acesso ao NFC foi negado.'
          : explain(err);
        finish(reject, new Error(msg || 'Gravação cancelada.'));
      }
    });
    reader.addEventListener('readingerror', () => {
      if (!busy) reject(new Error(MULTI_TAG_MSG));
      ctrl.abort();
    });
    reader.scan({ signal: ctrl.signal }).catch((err) => {
      const msg = explain(err);
      if (msg) reject(new Error(msg));
    });
    writeTag.cancel = () => finish(reject, new Error('Gravação cancelada.'));
  });
}

// Torna a etiqueta somente leitura. Operação permanente.
export async function makeReadOnly() {
  const reader = new NDEFReader();
  if (typeof reader.makeReadOnly !== 'function') {
    throw new Error('Este navegador não oferece a proteção somente leitura. Atualize o Chrome (versão 100 ou superior).');
  }
  try {
    await reader.makeReadOnly();
  } catch (err) {
    throw new Error(explain(err) || 'Operação cancelada.');
  }
}

// ---------- Sinais ----------
let audio = null;
// Deve ser chamada dentro de um toque do usuário (por exemplo, "Iniciar leitura").
export function unlockFeedback() {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state === 'suspended') audio.resume();
  } catch { audio = null; }
}

function tone(freq, ms, when = 0) {
  if (!audio) return;
  const t = audio.currentTime + when;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.frequency.value = freq;
  osc.type = 'sine';
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(0.3, t + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + ms / 1000 + 0.02);
}

export const feedback = {
  ok() { navigator.vibrate?.(80); tone(880, 120); },
  repeat() { navigator.vibrate?.(30); },
  warn() { navigator.vibrate?.([60, 60, 60]); tone(440, 140); tone(440, 140, 0.18); },
  found() { navigator.vibrate?.([200, 80, 200, 80, 400]); tone(660, 150); tone(880, 150, 0.16); tone(1175, 300, 0.32); },
};
