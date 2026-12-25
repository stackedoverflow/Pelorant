import { Button } from "react-aria-components/Button";
import { Menu, MenuItem, MenuTrigger } from "react-aria-components/Menu";
import { Popover } from "react-aria-components/Popover";

export interface Choice {
  id: string;
  label: string;
}

/** A button that opens a short list. `selected` marks the current choices. */
export function PickMenu({
  label,
  className,
  items,
  selected,
  onPick,
}: {
  label: React.ReactNode;
  className?: string;
  items: Choice[];
  selected?: string[];
  onPick: (id: string) => void;
}) {
  return (
    <MenuTrigger>
      <Button className={className ?? "button"}>{label}</Button>
      <Popover className="popover" placement="bottom end">
        <Menu onAction={(key) => onPick(String(key))}>
          {items.map((item) => (
            <MenuItem key={item.id} id={item.id} textValue={item.label}>
              <span className="tick" aria-hidden="true">
                {selected?.includes(item.id) ? "✓" : ""}
              </span>
              {item.label}
              {selected?.includes(item.id) ? <span className="sr-only">, chosen</span> : null}
            </MenuItem>
          ))}
        </Menu>
      </Popover>
    </MenuTrigger>
  );
}
