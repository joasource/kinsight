import { Pause, Play, RotateCcw } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import { urlArquivo } from "@/api/client";
import { cor, useVersaoTema } from "@/lib/theme";
import { dur } from "@/lib/format";

export interface PlayerHandle {
  alternar: () => void;
}

const VELOCIDADES = [0.75, 1, 1.25, 1.5, 2];

const Player = forwardRef<PlayerHandle, { id: number; autoPlay?: boolean }>(function Player({ id, autoPlay }, ref) {
  const box = useRef<HTMLDivElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const [tocando, setTocando] = useState(false);
  const [tempo, setTempo] = useState(0);
  const [total, setTotal] = useState(0);
  const [vel, setVel] = useState(1);
  const [erro, setErro] = useState(false);
  const [pronto, setPronto] = useState(false);
  const versao = useVersaoTema();

  useImperativeHandle(ref, () => ({ alternar: () => ws.current?.playPause() }), []);

  useEffect(() => {
    if (!box.current) return;
    setErro(false);
    setPronto(false);
    setTempo(0);
    const w = WaveSurfer.create({
      container: box.current,
      url: urlArquivo(id),
      height: 56,
      waveColor: cor("border-strong"),
      progressColor: cor("accent"),
      cursorColor: cor("warn"),
      cursorWidth: 2,
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      normalize: true,
      fetchParams: { credentials: "same-origin" },
    });
    ws.current = w;
    w.on("ready", (d) => {
      setTotal(d);
      setPronto(true);
      w.setPlaybackRate(vel, true);
      if (autoPlay) w.play().catch(() => undefined);
    });
    w.on("timeupdate", (t) => setTempo(t));
    w.on("play", () => setTocando(true));
    w.on("pause", () => setTocando(false));
    w.on("finish", () => setTocando(false));
    w.on("error", () => setErro(true));
    return () => {
      w.destroy();
      ws.current = null;
    };
    // Recria só ao trocar de áudio: a velocidade tem efeito próprio abaixo e autoPlay vale só na abertura.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, versao]);

  useEffect(() => {
    ws.current?.setPlaybackRate(vel, true);
  }, [vel]);

  if (erro)
    return (
      <div className="rounded-xl border border-border bg-surface-2 p-3">
        <div className="mb-2 text-xs text-muted">Forma de onda indisponível neste navegador — usando o player nativo.</div>
        <audio controls src={urlArquivo(id)} className="w-full" autoPlay={autoPlay} />
      </div>
    );

  return (
    <div className="rounded-xl border border-border bg-surface-2 p-3">
      <div className="flex items-center gap-3">
        <button
          className="grid size-11 shrink-0 place-items-center rounded-full bg-accent text-accent-ink transition hover:brightness-110 disabled:opacity-40"
          onClick={() => ws.current?.playPause()}
          disabled={!pronto}
          title="Reproduzir/pausar (espaço)"
        >
          {tocando ? <Pause className="size-5" /> : <Play className="ml-0.5 size-5" />}
        </button>
        <div ref={box} className="min-w-0 flex-1 cursor-pointer" />
      </div>
      <div className="mt-2 flex items-center justify-between text-xs text-muted">
        <span className="font-mono tabular-nums">
          {dur(tempo)} / {dur(total)}
        </span>
        <div className="flex items-center gap-1">
          <button className="btn btn-ghost px-1.5 py-0.5 text-xs" onClick={() => ws.current?.setTime(Math.max(0, tempo - 5))} title="Voltar 5 s">
            <RotateCcw className="size-3.5" /> 5s
          </button>
          {VELOCIDADES.map((v) => (
            <button
              key={v}
              onClick={() => setVel(v)}
              className={`rounded-md px-1.5 py-0.5 font-mono text-[0.6875rem] ${v === vel ? "bg-accent-soft text-accent" : "hover:text-text"}`}
            >
              {v}×
            </button>
          ))}
        </div>
      </div>
    </div>
  );
});

export default Player;
