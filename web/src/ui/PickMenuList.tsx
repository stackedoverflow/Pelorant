import { Button } from "react-aria-components/Button";
import { Menu, MenuItem, MenuTrigger } from "react-aria-components/Menu";
import { Popover } from "react-aria-components/Popover";

/** A button that opens a short list. */
export interface PickMenuProps {
  label: React.ReactNode;
  className?: string;
  items: { id: string; label: string }[];
  /** The current choices. */
  selected?: string[];
  onPick: (id: string) => void;
  defaultOpen?: boolean;
}

export default function PickMenuList({
  label,
  className = "button",
  items,
  selected,
  onPick,
  defaultOpen = false,
}: PickMenuProps) {
  return (
    <MenuTrigger defaultOpen={defaultOpen}>
      <Button className={className}>{label}</Button>
      <Popover className="popover" placement="bottom end">
        <Menu onAction={(key) => onPick(String(key))}>
          {items.map((item) => (
            <MenuItem key={item.id} id={item.id} textValue={item.label}>
              {selected && (
                <span className="tick-mark" aria-hidden="true">
                  {selected.includes(item.id) ? "✓" : ""}
                </span>
              )}
              {item.label}
              {selected?.includes(item.id) ? <span className="sr-only">, chosen</span> : null}
            </MenuItem>
          ))}
        </Menu>
      </Popover>
    </MenuTrigger>
  );
}
