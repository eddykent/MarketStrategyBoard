import { useEffect, useRef, type ReactNode } from "react";

/** A pop-up that only closes from its Close button or Esc, never from a click beside it (Edward, 2026-11-25:
 *  clicking off a dialog lost what was typed). */
export function Dialog({ open, title, onClose, children, wide = false }: {
  open: boolean; title: string; onClose: () => void; children: ReactNode; wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className={`modal${wide ? " wide" : ""}`} onClose={onClose} aria-label={title}>
      <div className="modal-head">
        <h2>{title}</h2>
        <button className="small-btn" onClick={onClose} aria-label="Close">Close</button>
      </div>
      <div className="modal-body">{open && children}</div>
    </dialog>
  );
}

/** "Are you sure?" with a red confirm button. */
export function Confirm({ open, title, message, confirm, onConfirm, onCancel }: {
  open: boolean; title: string; message: ReactNode; confirm: string; onConfirm: () => void; onCancel: () => void;
}) {
  return (
    <Dialog open={open} title={title} onClose={onCancel}>
      <div className="confirm">{message}</div>
      <div className="row-end">
        <button className="small-btn" onClick={onCancel}>Cancel</button>
        <button className="small-btn danger" onClick={onConfirm}>{confirm}</button>
      </div>
    </Dialog>
  );
}
