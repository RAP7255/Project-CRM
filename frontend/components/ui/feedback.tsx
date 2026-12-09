"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

export type ToastTone = "info" | "success" | "warning" | "danger";

export type ToastInput = {
  title: string;
  description?: string;
  tone?: ToastTone;
  durationMs?: number;
};

export type ConfirmInput = {
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "default" | "danger";
};

export type PromptInput = {
  title: string;
  description?: string;
  label?: string;
  placeholder?: string;
  defaultValue?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  required?: boolean;
  minLength?: number;
  type?: "text" | "password";
  validate?: (value: string) => string | null;
};

type ToastItem = ToastInput & { id: number; tone: ToastTone };

type ActiveDialog =
  | { kind: "confirm"; input: ConfirmInput; resolve: (value: boolean) => void }
  | { kind: "prompt"; input: PromptInput; resolve: (value: string | null) => void };

type FeedbackContextValue = {
  toast: (input: ToastInput) => void;
  dismissToast: (id: number) => void;
  confirm: (input: ConfirmInput) => Promise<boolean>;
  prompt: (input: PromptInput) => Promise<string | null>;
};

const FeedbackContext = createContext<FeedbackContextValue | null>(null);

const TONE_DOT: Record<ToastTone, string> = {
  info: "bg-sky-500",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-rose-500",
};

const TONE_LABEL: Record<ToastTone, string> = {
  info: "Information",
  success: "Success",
  warning: "Warning",
  danger: "Error",
};

const emptySubscribe = () => () => {};
const clientSnapshot = () => true;
const serverSnapshot = () => false;

function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(
    root.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  ).filter((element) => element.offsetParent !== null || element === document.activeElement);
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const mounted = useSyncExternalStore(emptySubscribe, clientSnapshot, serverSnapshot);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [dialog, setDialog] = useState<ActiveDialog | null>(null);
  const [promptValue, setPromptValue] = useState("");
  const [promptError, setPromptError] = useState("");
  const nextId = useRef(1);
  const timers = useRef(new Map<number, number>());
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const scheduled = timers.current;
    return () => {
      for (const timer of scheduled.values()) window.clearTimeout(timer);
      scheduled.clear();
    };
  }, []);

  const dismissToast = useCallback((id: number) => {
    const timer = timers.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      timers.current.delete(id);
    }
    setToasts((current) => current.filter((item) => item.id !== id));
  }, []);

  const toast = useCallback(
    (input: ToastInput) => {
      const id = nextId.current++;
      const item: ToastItem = { ...input, id, tone: input.tone ?? "info" };
      setToasts((current) => [...current.slice(-3), item]);
      const duration = input.durationMs ?? (item.tone === "danger" ? 9000 : item.tone === "warning" ? 7000 : 5000);
      const timer = window.setTimeout(() => dismissToast(id), duration);
      timers.current.set(id, timer);
    },
    [dismissToast],
  );

  const closeDialog = useCallback(
    (result: boolean | string | null) => {
      setDialog((current) => {
        if (!current) return null;
        if (current.kind === "confirm") current.resolve(result === true);
        else current.resolve(typeof result === "string" ? result : null);
        return null;
      });
      setPromptValue("");
      setPromptError("");
    },
    [],
  );

  const confirm = useCallback((input: ConfirmInput) => {
    return new Promise<boolean>((resolve) => {
      setDialog((current) => {
        if (current) {
          if (current.kind === "confirm") current.resolve(false);
          else current.resolve(null);
        }
        return { kind: "confirm", input, resolve };
      });
      setPromptValue("");
      setPromptError("");
    });
  }, []);

  const prompt = useCallback((input: PromptInput) => {
    return new Promise<string | null>((resolve) => {
      setDialog((current) => {
        if (current) {
          if (current.kind === "confirm") current.resolve(false);
          else current.resolve(null);
        }
        return { kind: "prompt", input, resolve };
      });
      setPromptValue(input.defaultValue ?? "");
      setPromptError("");
    });
  }, []);

  // Focus management, Escape handling, and looped Tab for the custom modal.
  useEffect(() => {
    if (!dialog) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const root = dialogRef.current;
    const first = root ? focusables(root)[0] : null;
    first?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeDialog(dialog?.kind === "confirm" ? false : null);
        return;
      }
      if (event.key !== "Tab" || !root) return;
      const items = focusables(root);
      if (items.length === 0) return;
      const firstItem = items[0];
      const lastItem = items[items.length - 1];
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    }

    document.addEventListener("keydown", onKeyDown);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      previous?.focus();
    };
  }, [dialog, closeDialog]);

  function submitPrompt() {
    if (!dialog || dialog.kind !== "prompt") return;
    const { input } = dialog;
    const value = promptValue.trim();
    if (input.required && !value) {
      setPromptError(`${input.label ?? "This field"} is required.`);
      return;
    }
    if (input.minLength && value.length < input.minLength) {
      setPromptError(`Use at least ${input.minLength} characters.`);
      return;
    }
    const custom = input.validate?.(value) ?? null;
    if (custom) {
      setPromptError(custom);
      return;
    }
    closeDialog(value);
  }

  return (
    <FeedbackContext.Provider value={{ toast, dismissToast, confirm, prompt }}>
      {children}

      {mounted &&
        createPortal(
          <>
            <div
              aria-live="polite"
              aria-label="Notifications"
              className="pointer-events-none fixed bottom-4 right-4 z-[110] flex w-[min(92vw,23rem)] flex-col gap-2"
            >
              {toasts.map((item) => (
                <div
                  key={item.id}
                  role={item.tone === "danger" ? "alert" : "status"}
                  className="toast-enter pointer-events-auto rounded-2xl border border-slate-200 bg-surface p-4 text-slate-900 shadow-xl"
                >
                  <div className="flex items-start gap-3">
                    <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${TONE_DOT[item.tone]}`} aria-hidden />
                    <div className="min-w-0 flex-1">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{TONE_LABEL[item.tone]}</p>
                      <p className="mt-0.5 text-sm font-semibold break-words">{item.title}</p>
                      {item.description && <p className="mt-1 text-xs leading-5 text-slate-500 break-words">{item.description}</p>}
                    </div>
                    <button
                      type="button"
                      onClick={() => dismissToast(item.id)}
                      className="rounded-lg px-1.5 text-lg leading-none text-slate-400 hover:text-slate-700"
                      aria-label="Dismiss notification"
                    >
                      ×
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {dialog && (
              <div className="fixed inset-0 z-[120] grid place-items-center bg-overlay/55 p-4 backdrop-blur-sm">
                <button
                  type="button"
                  className="absolute inset-0 h-full w-full cursor-default"
                  aria-label="Close dialog"
                  onClick={() => closeDialog(dialog.kind === "confirm" ? false : null)}
                />
                <div
                  ref={dialogRef}
                  role="dialog"
                  aria-modal="true"
                  aria-labelledby={titleId}
                  aria-describedby={dialog.input.description ? descriptionId : undefined}
                  className="relative w-full max-w-md rounded-2xl border border-slate-200 bg-surface p-6 text-slate-900 shadow-2xl"
                >
                  <h2 id={titleId} className="text-lg font-bold tracking-tight">
                    {dialog.input.title}
                  </h2>
                  {dialog.input.description && (
                    <p id={descriptionId} className="mt-2 text-sm leading-6 text-slate-500">
                      {dialog.input.description}
                    </p>
                  )}

                  {dialog.kind === "prompt" && (
                    <form
                      className="mt-4"
                      onSubmit={(event) => {
                        event.preventDefault();
                        submitPrompt();
                      }}
                    >
                      <label className="field-label">
                        {dialog.input.label ?? "Value"}
                        <input
                          autoFocus
                          type={dialog.input.type ?? "text"}
                          value={promptValue}
                          onChange={(event) => {
                            setPromptValue(event.target.value);
                            if (promptError) setPromptError("");
                          }}
                          className="input"
                          placeholder={dialog.input.placeholder}
                          minLength={dialog.input.minLength}
                          aria-invalid={promptError ? true : undefined}
                          aria-describedby={promptError ? `${titleId}-error` : undefined}
                        />
                      </label>
                      {promptError && (
                        <p id={`${titleId}-error`} role="alert" className="mt-2 text-xs font-medium text-rose-600">
                          {promptError}
                        </p>
                      )}
                      <div className="mt-6 flex justify-end gap-2">
                        <button type="button" className="soft-button" onClick={() => closeDialog(null)}>
                          {dialog.input.cancelLabel ?? "Cancel"}
                        </button>
                        <button type="submit" className="primary-button">
                          {dialog.input.confirmLabel ?? "Save"}
                        </button>
                      </div>
                    </form>
                  )}

                  {dialog.kind === "confirm" && (
                    <div className="mt-6 flex justify-end gap-2">
                      <button type="button" className="soft-button" onClick={() => closeDialog(false)}>
                        {dialog.input.cancelLabel ?? "Cancel"}
                      </button>
                      <button
                        type="button"
                        autoFocus
                        className={dialog.input.tone === "danger" ? "danger-button" : "primary-button"}
                        onClick={() => closeDialog(true)}
                      >
                        {dialog.input.confirmLabel ?? "Continue"}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>,
          document.body,
        )}
    </FeedbackContext.Provider>
  );
}

export function useFeedback(): FeedbackContextValue {
  const context = useContext(FeedbackContext);
  if (!context) throw new Error("useFeedback must be used inside FeedbackProvider");
  return context;
}
