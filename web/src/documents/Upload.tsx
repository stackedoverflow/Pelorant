// Files are chosen or dropped, then somebody is named who may read them, and only then sent.
import { useRouter } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { Button } from "react-aria-components/Button";
import type { Uploaded } from "../../../contracts/api";
import { useScope } from "../app/scope";
import { change, said } from "../lib/api";

export interface Group {
  group_id: string;
  name: string;
}

const LIMIT = 50 * 1024 * 1024;
const TYPES = ".pdf,.docx,.md,.markdown,.txt";

export function Upload({ groups }: { groups: Group[] }) {
  const { base } = useScope();
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [results, setResults] = useState<{ name: string; said: string; wrong?: boolean }[]>([]);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const take = (list: FileList) => {
    setFiles([...list]);
    setResults([]);
  };

  async function send() {
    setBusy(true);
    setResults([]);
    for (const file of files) {
      const body = new FormData();
      body.set("file", file);
      for (const id of chosen) body.append("access_groups", id);
      try {
        if (file.size > LIMIT)
          throw new Error("This file is larger than 50 MB. Split it and upload the parts.");
        const made = await change<Uploaded>("POST", `${base}/documents`, body);
        const said = made.unchanged
          ? "Already here, unchanged."
          : `Received as version ${made.version}. Reading it now.`;
        setResults((r) => [...r, { name: file.name, said }]);
      } catch (error) {
        setResults((r) => [...r, { name: file.name, said: said(error), wrong: true }]);
      }
      await router.invalidate();
    }
    setFiles([]);
    setBusy(false);
  }

  return (
    <section
      className="drop"
      aria-label="Upload documents"
      data-over={over || undefined}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        take(e.dataTransfer.files);
      }}
    >
      <p>
        <Button className="button" onPress={() => input.current?.click()}>
          Choose files
        </Button>
        <span> or drop them here. PDF, Word, Markdown or text, up to 50 MB each.</span>
      </p>
      <input
        ref={input}
        type="file"
        multiple
        accept={TYPES}
        hidden
        data-testid="files"
        onChange={(e) => {
          if (e.target.files) take(e.target.files);
          e.target.value = "";
        }}
      />
      {files.length > 0 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          <p>
            <b>{files.map((f) => f.name).join(", ")}</b>
          </p>
          <fieldset>
            <legend>Who may read {files.length === 1 ? "it" : "them"}?</legend>
            {groups.map((g) => (
              <label key={g.group_id}>
                <input
                  type="checkbox"
                  checked={chosen.includes(g.group_id)}
                  onChange={(e) =>
                    setChosen(
                      e.target.checked ? [...chosen, g.group_id] : chosen.filter((id) => id !== g.group_id),
                    )
                  }
                />
                {g.name}
              </label>
            ))}
            {groups.length === 0 && <p>No access group can be listed. An organisation admin makes them.</p>}
          </fieldset>
          <button type="submit" className="button primary" disabled={busy || chosen.length === 0}>
            {busy ? "Sending" : `Upload ${files.length === 1 ? "1 file" : `${files.length} files`}`}
          </button>
          {chosen.length === 0 && <span className="sub">Choose at least one group first.</span>}
        </form>
      )}
      <ul className="rows" aria-live="polite">
        {results.map((r) => (
          <li key={r.name} className={r.wrong ? "wrong" : undefined}>
            {r.name}: {r.said}
          </li>
        ))}
      </ul>
    </section>
  );
}
