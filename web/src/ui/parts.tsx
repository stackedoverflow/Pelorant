// What the list, document, release and analytics screens share.
import { useState } from "react";
import { Button } from "react-aria-components/Button";
import { Dialog } from "react-aria-components/Dialog";
import { Modal, ModalOverlay } from "react-aria-components/Modal";
import { said } from "../lib/api";
import { Icon } from "./Icon";
import { PickMenu } from "./PickMenu";

export type Tone = "pass" | "hold" | "fail";

/** A state in a word. The mark's shape carries the tone as well as its colour. */
export function State({ tone, children }: { tone: Tone | null; children: React.ReactNode }) {
  return (
    <span className="run-verdict" data-tone={tone ?? undefined}>
      {tone && <Icon name={tone} size={16} />}
      {children}
    </span>
  );
}

/** One choice as a word inside a sentence: pressing it lists the others. */
export function Choice({
  name,
  value,
  options,
  onPick,
}: {
  name: string;
  value: string;
  options: readonly (readonly [id: string, label: string])[];
  onPick: (id: string) => void;
}) {
  const shown = options.find(([id]) => id === value)?.[1] ?? value;
  return (
    <PickMenu
      className="link choice"
      label={
        <>
          <span className="sr-only">{name}: </span>
          {shown}
        </>
      }
      items={options.map(([id, label]) => ({ id, label }))}
      selected={[value]}
      onPick={onPick}
    />
  );
}

/**
 * For what can't be undone or changes what people are told. Says what will happen, takes the
 * reason it records, and stays open with the server's words if it is refused.
 */
export function Confirm({
  trigger,
  title,
  action,
  reason,
  onConfirm,
  primary,
  children,
}: {
  trigger: string;
  title: string;
  action: string;
  /** Asks for a reason, under this label. */
  reason?: string;
  onConfirm: (reason: string) => Promise<unknown>;
  primary?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState("");
  return (
    <>
      <Button className={primary ? "button primary" : "button"} onPress={() => setOpen(true)}>
        {trigger}
      </Button>
      <ModalOverlay className="overlay" isOpen={open} onOpenChange={setOpen} isDismissable>
        <Modal className="command-modal">
          <Dialog aria-label={title} className="confirm">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setBusy(true);
                setWrong("");
                onConfirm(text.trim())
                  .then(() => setOpen(false))
                  .catch((error: unknown) => setWrong(said(error)))
                  .finally(() => setBusy(false));
              }}
            >
              <h2>{title}</h2>
              {children}
              {reason && (
                <label className="field">
                  {reason}
                  <textarea required rows={2} value={text} onChange={(e) => setText(e.target.value)} />
                </label>
              )}
              {wrong && (
                <p className="wrong" role="alert">
                  {wrong}
                </p>
              )}
              <p className="confirm-actions">
                <Button className="button" onPress={() => setOpen(false)}>
                  Cancel
                </Button>
                <button type="submit" className="button primary" disabled={busy}>
                  {busy ? "Working" : action}
                </button>
              </p>
            </form>
          </Dialog>
        </Modal>
      </ModalOverlay>
    </>
  );
}
