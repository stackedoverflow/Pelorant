import { Suspense } from "react";
import { later } from "./later";
import type { PickMenuProps } from "./PickMenuList";

// The list and its overlay machinery arrive just after first paint. Until then the button waits.
const List = later(() => import("./PickMenuList"));

export function PickMenu(props: PickMenuProps) {
  const { label, className = "button" } = props;
  return (
    <Suspense
      fallback={
        <button type="button" className={className} disabled>
          {label}
        </button>
      }
    >
      <List {...props} />
    </Suspense>
  );
}
