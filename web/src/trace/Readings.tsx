// What each answer read, in prompt order: the first thing anyone asks of two answers.
import { count } from "../lib/format";
import { FATE } from "../lib/say";
import { changed, type Read, type Reading } from "./reading";
import "../styles/work.css";

/** Enough to see that two passages differ and how. The traces hold them whole. */
const SHOWN = 4;

interface Side {
  name: string;
  sent: boolean;
}

function Changes({ a, b, sides }: { a: string; b: string; sides: [Side, Side] }) {
  const found = changed(a, b);
  return (
    <>
      <dl className="changes">
        {found.slice(0, SHOWN).map((c, i) => (
          <div key={i}>
            {(["a", "b"] as const).map((which, n) => (
              <div key={which}>
                <dt>{sides[n]?.name}</dt>
                <dd>
                  {c.before} {c[which] ? <mark>{c[which]}</mark> : <mark>nothing here</mark>} {c.after}
                </dd>
              </div>
            ))}
          </div>
        ))}
      </dl>
      {found.length > SHOWN && <p className="sub">{count(found.length - SHOWN)} more places differ.</p>}
    </>
  );
}

const where = (read: Read, side: Side) =>
  side.sent ? `prompt ${read.place}${read.cited ? ", cited" : ""}` : `place ${read.place}, packed, not sent`;

function missed(read: Read) {
  if (!read.other) return "did not find this passage";
  const fate = FATE[read.other.fate as keyof typeof FATE] ?? read.other.fate;
  return `did not read it: ${fate.toLowerCase()}`;
}

export function Readings({ rows, sides }: { rows: Reading[]; sides: [Side, Side] }) {
  return (
    <ol className="readings">
      {rows.map(({ title, a, b }) => {
        const versions = a && b && a.version && b.version && a.version !== b.version;
        const texts = a && b && a.chunk !== b.chunk && a.text !== null && b.text !== null;
        const same =
          a && b && (a.chunk === b.chunk || (texts && changed(a.text ?? "", b.text ?? "").length === 0));
        const one = a ?? b;
        return (
          <li key={`${a?.chunk}-${b?.chunk}`} data-one={!(a && b) || undefined}>
            <h3>
              {title}
              {versions ? `, version ${a.version} against version ${b.version}` : ""}
              {!versions && one?.version ? `, version ${one.version}` : ""}
            </h3>
            <p className="readings-places">
              {[a, b].map((read, i) => (
                <span key={sides[i]?.name}>
                  <b>{sides[i]?.name}</b> {read ? where(read, sides[i] as Side) : missed((a ?? b) as Read)}
                </span>
              ))}
            </p>
            {a && b && (
              <p className="sub">
                {a.chunk === b.chunk
                  ? "The same passage."
                  : same
                    ? "The words are the same."
                    : texts
                      ? "The words differ:"
                      : "The words of one can't be shown, so they aren't compared."}
              </p>
            )}
            {texts && !same && <Changes a={a.text ?? ""} b={b.text ?? ""} sides={sides} />}
          </li>
        );
      })}
    </ol>
  );
}
