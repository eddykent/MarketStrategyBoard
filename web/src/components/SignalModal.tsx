import { useEffect, useRef, type ReactNode } from "react";

/** A dialog over the dashboard for the chosen signal. Esc, the Close button or a click outside closes it. */
export function SignalModal({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    const onClick = (e: MouseEvent) => { if (e.target === d) d.close(); };
    const onCloseEvent = () => onClose();
    d.addEventListener("click", onClick);
    d.addEventListener("close", onCloseEvent);
    return () => { d.removeEventListener("click", onClick); d.removeEventListener("close", onCloseEvent); };
  }, [onClose]);

  return <dialog ref={dialog} className="modal signal-modal" aria-label="Selected signal">{open ? children : null}</dialog>;
}
