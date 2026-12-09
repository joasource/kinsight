import { LoaderCircle, LockKeyhole } from "lucide-react";
import { useState } from "react";
import { Creditos } from "@/components/Creditos";
import { useAuth } from "@/lib/auth";

export default function Login() {
  const { login } = useAuth();
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  return (
    <div className="relative grid h-full place-items-center overflow-hidden px-4">
      <div
        className="pointer-events-none absolute inset-0 opacity-60"
        style={{
          background:
            "radial-gradient(600px 300px at 20% 10%, var(--accent-soft), transparent), radial-gradient(500px 300px at 90% 90%, rgba(129,140,248,.10), transparent)",
        }}
      />
      <form
        className="card relative w-full max-w-sm p-7 fade-in"
        style={{ boxShadow: "var(--shadow)" }}
        onSubmit={async (e) => {
          e.preventDefault();
          setErro("");
          setEnviando(true);
          try {
            await login(usuario, senha);
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Falha no login.");
          } finally {
            setEnviando(false);
          }
        }}
      >
        <div className="mb-6 flex items-center gap-3">
          <svg viewBox="0 0 32 32" className="size-10">
            <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
            <g fill="var(--accent)">
              <rect x="6" y="13" width="3" height="6" rx="1.5" />
              <rect x="11" y="9" width="3" height="14" rx="1.5" />
              <rect x="16" y="5" width="3" height="22" rx="1.5" />
              <rect x="21" y="11" width="3" height="10" rx="1.5" />
            </g>
            <circle cx="25" cy="24" r="4" fill="none" stroke="var(--warn)" strokeWidth="2" />
          </svg>
          <div>
            <div className="text-lg font-semibold tracking-tight">kinsight</div>
            <div className="text-xs text-muted">Análise forense de conversas apreendidas</div>
          </div>
        </div>
        <div className="mb-5 space-y-1.5">
          <div className="flex flex-wrap gap-1">
            {["WhatsApp", "Cellebrite UFDR", "iPhone", "Android", "Nuvem"].map((x) => (
              <span key={x} className="chip text-[0.6875rem]">
                {x}
              </span>
            ))}
          </div>
          <div className="text-[0.6875rem] text-faint">Texto · áudio · imagem · vídeo · documento, com apoio de IA</div>
        </div>
        <div className="space-y-3">
          <input
            className="input w-full"
            placeholder="Usuário"
            autoFocus
            autoComplete="username"
            value={usuario}
            onChange={(e) => setUsuario(e.target.value)}
          />
          <input
            className="input w-full"
            placeholder="Senha"
            type="password"
            autoComplete="current-password"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
          />
          {erro && <div className="text-sm text-danger">{erro}</div>}
          <button className="btn btn-primary w-full justify-center py-2" disabled={!usuario || !senha || enviando}>
            {enviando ? <LoaderCircle className="size-4 animate-spin" /> : <LockKeyhole className="size-4" />}
            Entrar
          </button>
        </div>
        <p className="mt-6 text-center text-[0.6875rem] leading-relaxed text-faint">
          Acesso restrito. Material sob sigilo. As ações realizadas são registradas.
        </p>
        <Creditos className="mt-4 border-t border-border pt-4" />
      </form>
    </div>
  );
}
