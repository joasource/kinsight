/** Nomes e cores dos grupos de eventos do aparelho (a ordem é a da linha do tempo). */
export const GRUPOS: Record<string, { rotulo: string; classe: string }> = {
  energia: { rotulo: "Ligar e desligar", classe: "bg-surface-3 text-fg" },
  app: { rotulo: "Apps", classe: "bg-accent-soft text-accent" },
  notificacao: { rotulo: "Notificações", classe: "bg-surface-3 text-muted" },
  conexao: { rotulo: "Conexões", classe: "bg-surface-3 text-accent-2" },
  evento: { rotulo: "Outros eventos", classe: "bg-surface-3 text-muted" },
};

export const DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

/** O nome do app sem o prefixo do pacote quando é longo (com.exemplo.chat → exemplo.chat), só para caber na linha. */
export const nomeApp = (app: string | null | undefined) => (app ? app.replace(/^com\./, "") : "—");
