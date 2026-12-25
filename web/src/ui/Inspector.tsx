import { useEffect, useRef } from "react";
import { Button } from "react-aria-components/Button";
import { Dialog } from "react-aria-components/Dialog";
import { Modal, ModalOverlay } from "react-aria-components/Modal";

export interface Crumb {
  label: string;
  /** Absent on the level being shown. */
  go?: () => void;
}

export interface InspectorProps {
  label: string;
  /** Beside the page on wide screens, a sheet over it otherwise. */
  docked: boolean;
  path: Crumb[];
  title: string;
  /** Changes whenever the person moves to another level, so focus can follow. */
  level: string;
  onClose: () => void;
  children: React.ReactNode;
}

function Body({ path, title, level, onClose, children }: InspectorProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [level]);
  return (
    <div className="inspector-body">
      <div className="inspector-bar">
        <nav aria-label="Path">
          <ol className="path">
            {path.map((crumb) => (
              <li key={crumb.label}>
                {crumb.go ? (
                  <Button className="link" onPress={crumb.go}>
                    {crumb.label}
                  </Button>
                ) : (
                  <span aria-current="page">{crumb.label}</span>
                )}
              </li>
            ))}
          </ol>
        </nav>
        <Button className="button" onPress={onClose}>
          Close
        </Button>
      </div>
      <h2 ref={heading} tabIndex={-1}>
        {title}
      </h2>
      {children}
    </div>
  );
}

export default function Inspector(props: InspectorProps) {
  if (props.docked) {
    return (
      <aside className="inspector" aria-label={props.label}>
        <Body {...props} />
      </aside>
    );
  }
  return (
    <ModalOverlay className="overlay" isOpen onOpenChange={(open) => !open && props.onClose()}>
      <Modal className="sheet">
        <Dialog aria-label={props.label}>
          <Body {...props} />
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
