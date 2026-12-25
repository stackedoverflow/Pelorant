import { type ComponentType, lazy, useState } from "react";

/**
 * A component loaded apart from the main script. Once fetched it renders at once: React holds a
 * suspended reveal back for about 300 ms, which would be felt on the first click.
 */
export function later<P extends object>(load: () => Promise<{ default: ComponentType<P> }>) {
  let ready: ComponentType<P> | undefined;
  const fetch = () =>
    load().then((module) => {
      ready = module.default;
      return module;
    });
  const Waiting = lazy(fetch) as unknown as ComponentType<P>;
  function Later(props: P) {
    // Chosen once per mount, so arriving code never remounts what is on screen.
    const [Component] = useState(() => ready ?? Waiting);
    return <Component {...props} />;
  }
  return Object.assign(Later, { preload: () => void fetch() });
}
