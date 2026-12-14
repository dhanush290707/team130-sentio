import { useEffect, useId, useRef } from 'react';

export default function DecisionDialog({
  open,
  title,
  confirmLabel,
  confirmVariant = 'primary',
  busy = false,
  confirmDisabled = false,
  onCancel,
  onConfirm,
  children,
}) {
  const dialogRef = useRef(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open) {
      if (!dialog.open) {
        dialog.showModal();
      }
    } else if (dialog.open) {
      dialog.returnValue = '';
      dialog.close();
    }
  }, [open]);

  const handleClose = () => {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.returnValue = '';
    }
    onCancel?.();
  };

  return (
    <dialog
      ref={dialogRef}
      className="sentio-dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        if (busy) {
          e.preventDefault();
          return;
        }
        e.preventDefault();
        handleClose();
      }}
    >
      <div className="sentio-dialog-body">
        <h2 id={titleId} className="sentio-dialog-title">
          {title}
        </h2>

        <div className="sentio-dialog-content">{children}</div>

        <div className="sentio-dialog-actions">
          <button
            type="button"
            className="btn btn-secondary"
            autoFocus
            disabled={busy}
            onClick={handleClose}
          >
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${confirmVariant === 'danger' ? 'btn-danger' : 'btn-primary'}`}
            disabled={busy || confirmDisabled}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
}
