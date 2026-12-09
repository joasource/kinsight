import { useEffect, useState } from "react";
import { usePreferencia } from "@/lib/preferencias";

// A aparência (tema, destaque, texto, densidade, cantos) é aplicada por lib/preferencias.ts.

/** Tema em vigor: "sistema" vira claro ou escuro conforme o aparelho. */
export function temaEfetivo(tema: string): "claro" | "escuro" {
  if (tema === "claro") return "claro";
  if (tema === "sistema") return window.matchMedia?.("(prefers-color-scheme: dark)").matches === false ? "claro" : "escuro";
  return "escuro";
}

/** Escuro ⇄ claro para o botão do menu do usuário: alterna o que está na tela (o "sistema" vira a escolha fixa oposta;
 * o alto contraste volta para o claro). `tema` é o efetivo, para o ícone. */
export function useTema() {
  const [escolha, setTema] = usePreferencia("aparencia.tema");
  const tema = temaEfetivo(escolha);
  useVersaoTema(); // o sistema trocou de tema: reavalia o ícone
  return { tema, escolha, alternar: () => setTema(tema === "claro" ? "escuro" : "claro") };
}

/** Lê um token de cor do CSS (para ECharts/Cytoscape). */
export function cor(nome: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${nome}`).trim();
}

/** Re-renderiza quando a aparência muda. */
export function useVersaoTema(): number {
  const [v, setV] = useState(0);
  useEffect(() => {
    const f = () => setV((x) => x + 1);
    window.addEventListener("kinsight-tema", f);
    return () => window.removeEventListener("kinsight-tema", f);
  }, []);
  return v;
}

/** Paleta categórica para séries (contas, tipos). */
export const PALETA = ["#22d3ee", "#a78bfa", "#f59e0b", "#34d399", "#f472b6", "#60a5fa", "#fb7185", "#facc15"];
