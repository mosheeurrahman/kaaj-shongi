import { useEffect, useId, useRef } from "react";
import "./BookingActions.css";

export default function BookingConfirmationDialog({
  title, trigger, returnFocusRef, busy, onClose, onSubmit, children, actions, closeLabel = "Close", className = "",
}) {
  const dialogRef = useRef(null);
  const closeRef = useRef(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    const returnFocus = returnFocusRef?.current;
    dialog.showModal();
    closeRef.current.focus();

    return () => {
      dialog.close();
      if (trigger.isConnected && !trigger.disabled) trigger.focus();
      else returnFocus?.focus();
    };
  }, [trigger, returnFocusRef]);

  return (
    <dialog ref={dialogRef} className={`booking-management__dialog ${className}`} aria-labelledby={titleId}
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <form onSubmit={onSubmit}>
        <h2 id={titleId}>{title}</h2>
        {children}
        <div className="booking-management__actions">
          <button ref={closeRef} type="button" className="booking-management__button" onClick={onClose} disabled={busy}>
            {closeLabel}
          </button>
          {actions}
        </div>
      </form>
    </dialog>
  );
}
