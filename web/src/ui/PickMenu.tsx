import { useEffect, useState } from "react";
import { Button } from "react-aria-components/Button";
import type { PickMenuProps } from "./PickMenuList";

// The list and its overlay machinery arrive just after first paint.
let Ready: typeof import("./PickMenuList").default | undefined;
const load = () => import("./PickMenuList").then((module) => (Ready = module.default));

/** A button that opens a short list. A press before the list arrives opens it on arrival. */
export function PickMenu(props: PickMenuProps) {
  const [List, setList] = useState(() => Ready);
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (!List) void load().then((loaded) => setList(() => loaded));
  }, [List]);
  if (List) return <List {...props} defaultOpen={wanted} />;
  return (
    <Button className={props.className ?? "button"} onPress={() => setWanted(true)}>
      {props.label}
    </Button>
  );
}
