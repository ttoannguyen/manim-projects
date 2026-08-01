import { AlertCircle, CheckCircle2, X } from "lucide-react";

interface NoticeProps {
  children: string;
  kind?: "error" | "success";
  onClose?: () => void;
}

export function Notice({ children, kind = "error", onClose }: NoticeProps) {
  const success = kind === "success";
  return (
    <div
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm ${
        success
          ? "border-accent/25 bg-accent/8 text-[#dfffc0]"
          : "border-red-400/25 bg-red-400/8 text-red-100"
      }`}
    >
      {success ? <CheckCircle2 className="mt-0.5 shrink-0" size={16} /> : <AlertCircle className="mt-0.5 shrink-0" size={16} />}
      <span className="min-w-0 flex-1">{children}</span>
      {onClose && (
        <button aria-label="Đóng" className="text-current opacity-60 hover:opacity-100" onClick={onClose}>
          <X size={15} />
        </button>
      )}
    </div>
  );
}
