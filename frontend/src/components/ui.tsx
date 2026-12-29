import { AlertTriangle, CheckCircle2, CircleDashed, CircleSlash2, Clock3, Info, Loader2, X, XCircle } from "lucide-react";
import {
  createContext,
  type ButtonHTMLAttributes,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Status } from "../lib/api";
import { STATUS } from "../lib/format";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "normal" | "small";
  icon?: ReactNode;
  busy?: boolean;
};

export function Button({ variant = "secondary", size = "normal", icon, busy, children, className = "", disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" className={`btn btn-${variant} btn-${size} ${className}`} disabled={disabled || busy} {...rest}>
      {busy ? <Loader2 className="spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function IconButton({ label, children, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" className={`icon-btn ${className}`} aria-label={label} title={label} {...rest}>
      {children}
    </button>
  );
}

export function PageHeader({ title, children, lead }: { title: string; lead?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </header>
  );
}

const STATUS_ICON: Record<Status, ReactNode> = {
  preparing: <Loader2 className="spin" aria-hidden />,
  ready: <CircleDashed aria-hidden />,
  queued: <Clock3 aria-hidden />,
  processing: <Loader2 className="spin" aria-hidden />,
  done: <CheckCircle2 aria-hidden />,
  failed: <XCircle aria-hidden />,
  cancelled: <CircleSlash2 aria-hidden />,
};

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`badge badge-${status}`}>
      {STATUS_ICON[status]}
      {STATUS[status]}
    </span>
  );
}

export function Progress({ value, label }: { value: number | null; label: string }) {
  const percent = value === null ? undefined : Math.round(value * 100);
  return (
    <div className="progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
      <div className={value === null ? "progress-fill waiting" : "progress-fill"} style={value === null ? undefined : { width: `${value * 100}%` }} />
    </div>
  );
}

export function Notice({ kind = "info", children }: { kind?: "info" | "warning" | "error"; children: ReactNode }) {
  return (
    <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : undefined}>
      {kind === "info" ? <Info aria-hidden /> : <AlertTriangle aria-hidden />}
      <div>{children}</div>
    </div>
  );
}

export function Dialog({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "dialog wide" : "dialog"}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === ref.current && onClose()}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <IconButton label="Bağla" onClick={onClose}>
          <X aria-hidden />
        </IconButton>
      </div>
      <div className="dialog-body">{children}</div>
      {footer && <div className="dialog-foot">{footer}</div>}
    </dialog>
  );
}

interface Question {
  title: string;
  body: ReactNode;
  confirm: string;
  danger?: boolean;
}

type ToastKind = "success" | "error" | "info";
interface Feedback {
  toast: (text: string, kind?: ToastKind) => void;
  /** Shows the message of any thrown error. */
  fail: (error: unknown) => void;
  ask: (question: Question) => Promise<boolean>;
}

const FeedbackContext = createContext<Feedback | null>(null);

export function useFeedback(): Feedback {
  const value = useContext(FeedbackContext);
  if (!value) throw new Error("FeedbackProvider is missing");
  return value;
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<{ id: number; text: string; kind: ToastKind }[]>([]);
  const [question, setQuestion] = useState<(Question & { answer: (yes: boolean) => void }) | null>(null);
  const next = useRef(1);

  const toast = useCallback((text: string, kind: ToastKind = "success") => {
    const id = next.current++;
    setToasts((list) => [...list.filter((t) => t.text !== text).slice(-3), { id, text, kind }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), kind === "error" ? 8000 : 3500);
  }, []);

  const value = useMemo<Feedback>(
    () => ({
      toast,
      fail: (error) => toast(error instanceof Error ? error.message : "Gözlənilməz xəta baş verdi.", "error"),
      ask: (q) => new Promise((resolve) => setQuestion({ ...q, answer: resolve })),
    }),
    [toast],
  );

  const answer = (yes: boolean) => {
    question?.answer(yes);
    setQuestion(null);
  };

  return (
    <FeedbackContext.Provider value={value}>
      {children}
      {question && (
        <Dialog
          title={question.title}
          onClose={() => answer(false)}
          footer={
            <>
              <Button onClick={() => answer(false)}>Ləğv et</Button>
              <Button variant={question.danger ? "danger" : "primary"} onClick={() => answer(true)} autoFocus>
                {question.confirm}
              </Button>
            </>
          }
        >
          {question.body}
        </Dialog>
      )}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            {t.kind === "error" ? <XCircle aria-hidden /> : t.kind === "info" ? <Info aria-hidden /> : <CheckCircle2 aria-hidden />}
            <span>{t.text}</span>
            <IconButton label="Bağla" onClick={() => setToasts((list) => list.filter((x) => x.id !== t.id))}>
              <X aria-hidden />
            </IconButton>
          </div>
        ))}
      </div>
    </FeedbackContext.Provider>
  );
}

export function Field({ label, hint, children, htmlFor }: { label: string; hint?: ReactNode; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (value: boolean) => void; label: string }) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span className="switch-track" aria-hidden />
      <span>{label}</span>
    </label>
  );
}
