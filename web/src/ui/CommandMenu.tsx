import { useEffect } from "react";
import { Autocomplete, useFilter } from "react-aria-components/Autocomplete";
import { Dialog } from "react-aria-components/Dialog";
import { Input } from "react-aria-components/Input";
import { Header, Menu, MenuItem, MenuSection } from "react-aria-components/Menu";
import { Modal, ModalOverlay } from "react-aria-components/Modal";
import { SearchField } from "react-aria-components/SearchField";

export interface Command {
  id: string;
  section: string;
  label: string;
  run: () => void;
}

export function CommandMenu({
  commands,
  isOpen,
  onOpenChange,
}: {
  commands: Command[];
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { contains } = useFilter({ sensitivity: "base" });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(true);
      }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [onOpenChange]);

  return (
    <ModalOverlay className="overlay" isOpen={isOpen} onOpenChange={onOpenChange} isDismissable>
      <Modal className="command-modal">
        <Dialog aria-label="Commands">
          <Autocomplete filter={contains}>
            <SearchField aria-label="Find a command" autoFocus>
              <Input placeholder="Find a command" />
            </SearchField>
            <Menu
              className="command-list"
              onAction={(key) => {
                onOpenChange(false);
                commands.find((c) => c.id === key)?.run();
              }}
              renderEmptyState={() => <p>No command matches.</p>}
            >
              {[...new Set(commands.map((c) => c.section))].map((section) => (
                <MenuSection key={section} id={section}>
                  <Header>{section}</Header>
                  {commands
                    .filter((c) => c.section === section)
                    .map((c) => (
                      <MenuItem key={c.id} id={c.id}>
                        {c.label}
                      </MenuItem>
                    ))}
                </MenuSection>
              ))}
            </Menu>
          </Autocomplete>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
