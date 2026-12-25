// Where the reader is on a long screen, and a way to the other parts. Each part has an address.
import { useEffect, useState } from "react";

export function SectionIndex({ sections }: { sections: readonly (readonly [string, string, string])[] }) {
  const [here, setHere] = useState<string>();
  useEffect(() => {
    // The last section whose top has passed under the index is the one being read.
    const follow = () => {
      const passed = sections.filter(
        ([id]) => (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) < 120,
      );
      const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
      setHere((atEnd ? sections.at(-1) : passed.at(-1))?.[0] ?? sections[0]?.[0]);
    };
    // The screen is drawn after its data arrives, so the browser's own jump came too early.
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
    follow();
    addEventListener("scroll", follow, { passive: true });
    return () => removeEventListener("scroll", follow);
  }, [sections]);
  return (
    <nav className="section-index" aria-label="On this page">
      <ul>
        {sections.map(([id, , short]) => (
          <li key={id}>
            <a href={`#${id}`} aria-current={here === id ? "location" : undefined}>
              {short}
            </a>
          </li>
        ))}
      </ul>
      <label>
        Jump to
        <select value={here} onChange={(e) => location.assign(`#${e.target.value}`)}>
          {sections.map(([id, , short]) => (
            <option key={id} value={id}>
              {short}
            </option>
          ))}
        </select>
      </label>
    </nav>
  );
}
