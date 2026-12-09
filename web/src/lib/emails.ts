/** O endereço de um fio na página E-mails (o link antigo de conversa leva até ele). */
export function urlDoFio(fio: string, conta: number | null): string {
  const q = new URLSearchParams({ fio });
  if (conta != null) q.set("conta", String(conta));
  return `/emails?${q}`;
}
