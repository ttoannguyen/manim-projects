import { ArrowLeft, Settings2, Sparkles } from "lucide-react";
import type { ReactNode } from "react";

interface LayoutProps {
  children: ReactNode;
  page: "studio" | "admin";
  providerLabel?: string;
}

export function Layout({ children, page, providerLabel }: LayoutProps) {
  return (
    <div className="mx-auto min-h-screen w-full max-w-[1480px] px-4 pb-10 sm:px-7">
      <header className="mb-7 flex min-h-[76px] items-center justify-between border-b border-line">
        <a className="flex items-center gap-3 font-bold tracking-tight" href="/">
          <span className="grid size-9 place-items-center rounded-xl bg-accent text-[15px] font-black text-black">
            M
          </span>
          <span>AI Manim Studio</span>
        </a>
        <div className="flex items-center gap-3 text-sm text-muted">
          {page === "studio" ? (
            <>
              <span className="hidden items-center gap-2 md:flex">
                <span className="size-2 rounded-full bg-accent shadow-[0_0_14px_#b8ff5a]" />
                {providerLabel ?? "Đang tải provider…"}
              </span>
              <a className="btn-secondary" href="/admin">
                <Settings2 size={15} />
                Cấu hình LLM
              </a>
            </>
          ) : (
            <>
              <span className="hidden rounded-full border border-accent/25 bg-accent/10 px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider text-accent sm:block">
                Local admin
              </span>
              <a className="btn-secondary" href="/">
                <ArrowLeft size={15} />
                Về Studio
              </a>
            </>
          )}
        </div>
      </header>
      {children}
      <footer className="mt-8 flex items-center justify-center gap-2 text-xs text-muted">
        <Sparkles size={13} className="text-accent" />
        SceneSpec-first animation workflow
      </footer>
    </div>
  );
}
