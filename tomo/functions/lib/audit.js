// Histórico de auditoria. Devolve a instrução preparada para poder entrar em lotes (batch).
export function auditStmt(db, user, action, entity, entityId, details) {
  return db.prepare('INSERT INTO audit (user_id, action, entity, entity_id, details) VALUES (?,?,?,?,?)')
    .bind(user ? user.id : null, action, entity, entityId == null ? null : String(entityId), details || null);
}

export async function audit(db, user, action, entity, entityId, details) {
  await auditStmt(db, user, action, entity, entityId, details).run();
}
