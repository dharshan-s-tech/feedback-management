/** Internal codes such as "ticket.comment_added" as readable text: "Ticket comment added". */
export const readable = (code: string): string => {
  const text = code.replace(/[._]+/g, ' ').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** The name of a ticket status, with the client's name for it when two statuses are named alike. */
export const statusLabel = (status: { id: string; name: string; client_label?: string }, all: Array<{ id: string; name: string }>): string =>
  status.client_label && status.client_label !== status.name && all.some((s) => s.id !== status.id && s.name === status.name) ? `${status.name} (${status.client_label})` : status.name;

/** A calendar day such as "2026-12-30" in the reader's own date format. Read as local time, so it stays the same day everywhere. */
export const dayLabel = (day?: string | null): string => (day ? new Date(`${day}T00:00`).toLocaleDateString() : '—');
