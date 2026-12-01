// Persist unsent drafts synchronously before any network request/navigation.
export function draftKey(session, question) { return `pdf-quiz-draft:${session}:${question}`; }
export function recoverDraft(storage, session, question, saved) {
  const value = storage.getItem(draftKey(session, question));
  return value === null ? saved || '' : value;
}
export function rememberDraft(storage, session, question, value) {
  storage.setItem(draftKey(session, question), value);
}
export function clearDraft(storage, session, question, acknowledged, current) {
  const key=draftKey(session, question);
  if (acknowledged === current && storage.getItem(key) === acknowledged) storage.removeItem(key);
}
