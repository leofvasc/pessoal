-- Tomo: esquema inicial do banco D1 (SQLite).
-- Separação central: livro (edição) -> exemplar (cópia física) -> etiqueta (link NFC).

PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  name          TEXT    NOT NULL,
  email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT    NOT NULL,
  role          TEXT    NOT NULL CHECK (role IN ('admin','editor','conferente','leitor')),
  active        INTEGER NOT NULL DEFAULT 1,
  tours         TEXT    NOT NULL DEFAULT '{}',   -- JSON: {"tela": versão concluída}
  active_box_id INTEGER,                         -- caixa em uso (para iPhone/ficha)
  active_box_mode TEXT CHECK (active_box_mode IN ('encher','conferir')),
  created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE sessions (
  id_hash    TEXT    PRIMARY KEY,               -- SHA-256 do token do cookie
  user_id    INTEGER NOT NULL REFERENCES users(id),
  csrf       TEXT    NOT NULL,
  expires_at TEXT    NOT NULL,
  created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_sessions_user ON sessions(user_id);

CREATE TABLE login_attempts (
  key        TEXT    PRIMARY KEY,               -- e-mail ou IP
  failures   INTEGER NOT NULL,
  first_at   TEXT    NOT NULL,
  locked_until TEXT
);

CREATE TABLE locations (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  name       TEXT    NOT NULL,
  kind       TEXT    NOT NULL DEFAULT 'estante' CHECK (kind IN ('comodo','estante','prateleira','outro')),
  parent_id  INTEGER REFERENCES locations(id),
  notes      TEXT,
  active     INTEGER NOT NULL DEFAULT 1,
  created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE books (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  title      TEXT    NOT NULL,
  author     TEXT,
  publisher  TEXT,
  edition    TEXT,
  year       TEXT,
  isbn       TEXT,
  notes      TEXT,
  cover_key  TEXT,                               -- 'd1:<id>' ou 'r2:<chave>'
  search     TEXT    NOT NULL DEFAULT '',        -- título+autor sem acento, minúsculo
  created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE covers (
  book_id    INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
  mime       TEXT    NOT NULL,
  data       BLOB    NOT NULL
);

CREATE TABLE copies (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  book_id     INTEGER NOT NULL REFERENCES books(id),
  code        TEXT,
  location_id INTEGER REFERENCES locations(id),
  status      TEXT    NOT NULL DEFAULT 'acervo' CHECK (status IN ('acervo','emprestado','extraviado','baixado')),
  notes       TEXT,
  last_seen_at TEXT,
  created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_copies_book ON copies(book_id);
CREATE INDEX idx_copies_location ON copies(location_id);

CREATE TABLE tags (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  token          TEXT    NOT NULL UNIQUE,
  copy_id        INTEGER NOT NULL REFERENCES copies(id),
  serial         TEXT,
  status         TEXT    NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente','ativa','desativada')),
  read_only      INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  written_at     TEXT,
  deactivated_at TEXT,
  deactivation_reason TEXT
);
CREATE INDEX idx_tags_copy ON tags(copy_id);
-- No máximo uma etiqueta ativa por exemplar.
CREATE UNIQUE INDEX uq_tags_one_active ON tags(copy_id) WHERE status = 'ativa';

CREATE TABLE check_sessions (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  location_id INTEGER REFERENCES locations(id),
  started_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  finished_at TEXT
);

CREATE TABLE searches (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL REFERENCES users(id),
  copy_id    INTEGER NOT NULL REFERENCES copies(id),
  status     TEXT    NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa','encontrada','encerrada')),
  started_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  ended_at   TEXT
);
CREATE INDEX idx_searches_user ON searches(user_id, status);

CREATE TABLE moves (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT    NOT NULL,
  origin      TEXT,
  destination TEXT,
  status      TEXT    NOT NULL DEFAULT 'andamento' CHECK (status IN ('andamento','concluida')),
  created_by  INTEGER REFERENCES users(id),
  created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  finished_at TEXT
);

CREATE TABLE boxes (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  move_id     INTEGER NOT NULL REFERENCES moves(id),
  number      INTEGER NOT NULL,
  token       TEXT    NOT NULL UNIQUE,
  status      TEXT    NOT NULL DEFAULT 'aberta' CHECK (status IN ('aberta','fechada','recebida','conferida')),
  version     INTEGER NOT NULL DEFAULT 0,        -- 0 = nunca fechada; aumenta quando a lista muda
  dirty       INTEGER NOT NULL DEFAULT 1,        -- lista mudou desde o último fechamento
  destination_room TEXT,
  created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  closed_at   TEXT,
  UNIQUE (move_id, number)
);

CREATE TABLE box_items (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  move_id        INTEGER NOT NULL REFERENCES moves(id),
  box_id         INTEGER REFERENCES boxes(id),   -- NULL: lido no destino sem ter sido encaixotado
  copy_id        INTEGER NOT NULL REFERENCES copies(id),
  added_by       INTEGER REFERENCES users(id),
  added_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  checked_box_id INTEGER REFERENCES boxes(id),   -- caixa em que foi conferido no destino
  checked_by     INTEGER REFERENCES users(id),
  checked_at     TEXT,
  UNIQUE (move_id, copy_id)                      -- um exemplar em uma só caixa por mudança
);
CREATE INDEX idx_box_items_box ON box_items(box_id);
CREATE INDEX idx_box_items_checked ON box_items(checked_box_id);

CREATE TABLE readings (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  tag_id     INTEGER REFERENCES tags(id),
  copy_id    INTEGER NOT NULL REFERENCES copies(id),
  user_id    INTEGER REFERENCES users(id),
  context    TEXT    NOT NULL,                   -- consulta, conferencia, busca, caixa-encher, caixa-conferir
  session_id INTEGER REFERENCES check_sessions(id),
  box_id     INTEGER REFERENCES boxes(id),
  location_id INTEGER REFERENCES locations(id),
  read_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_readings_copy ON readings(copy_id, read_at);
CREATE INDEX idx_readings_session ON readings(session_id);

CREATE TABLE audit (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER REFERENCES users(id),
  action     TEXT    NOT NULL,
  entity     TEXT    NOT NULL,
  entity_id  TEXT,
  details    TEXT,
  at         TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_audit_at ON audit(at);
