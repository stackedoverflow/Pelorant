// The example data is only worth anything while it has the server's shape. A field that only the
// examples have is one the screens can come to rely on and a real report never sends.
import { describe, expect, it } from "vitest";
import schema from "../../../contracts/records.schema.json";
import { ALONE, alone } from "../../fixtures/api/alone";

type Schema = Record<string, unknown>;
const DEFS = schema.$defs as unknown as Record<string, Schema>;

const kind = (value: unknown) =>
  value === null
    ? "null"
    : Array.isArray(value)
      ? "array"
      : Number.isInteger(value)
        ? "integer"
        : typeof value;

/** The keywords records.schema.json uses. Any other throws, so a new one can't pass unchecked. */
function problems(value: unknown, rule: Schema, at: string): string[] {
  const out: string[] = [];
  const bad = (text: string) => out.push(`${at}: ${text}`);
  const fields =
    kind(value) === "object" ? (value as Record<string, unknown>) : ({} as Record<string, unknown>);
  const properties = (rule.properties ?? {}) as Record<string, Schema>;
  for (const [keyword, wanted] of Object.entries(rule)) {
    switch (keyword) {
      case "description":
      case "format":
      case "properties":
        break;
      case "$ref": {
        const target = DEFS[String(wanted).replace("#/$defs/", "")];
        if (!target) throw new Error(`unknown $ref ${String(wanted)}`);
        out.push(...problems(value, target, at));
        break;
      }
      case "type": {
        const allowed = [wanted].flat() as string[];
        const is = kind(value);
        if (!allowed.includes(is) && !(is === "integer" && allowed.includes("number")))
          bad(`is ${is}, not ${allowed.join(" or ")}`);
        break;
      }
      case "anyOf":
        if (!(wanted as Schema[]).some((one) => problems(value, one, at).length === 0))
          bad("matches none of the allowed shapes");
        break;
      case "enum":
        if (!(wanted as unknown[]).includes(value)) bad(`${JSON.stringify(value)} is not an allowed value`);
        break;
      case "const":
        if (value !== wanted) bad(`must be ${JSON.stringify(wanted)}`);
        break;
      case "required":
        if (kind(value) === "object")
          for (const name of wanted as string[]) if (!(name in fields)) bad(`lacks ${name}`);
        break;
      case "additionalProperties":
        for (const [name, held] of Object.entries(fields)) {
          if (name in properties) continue;
          if (wanted === false) bad(`has ${name}, which the contract doesn't`);
          else if (typeof wanted === "object") out.push(...problems(held, wanted as Schema, `${at}.${name}`));
        }
        break;
      case "items":
        if (Array.isArray(value))
          out.push(...value.flatMap((one, i) => problems(one, wanted as Schema, `${at}[${i}]`)));
        break;
      case "minItems":
        if (Array.isArray(value) && value.length < Number(wanted)) bad(`has fewer than ${String(wanted)}`);
        break;
      default:
        throw new Error(`this check doesn't know the keyword ${keyword}`);
    }
  }
  if (kind(value) === "object")
    for (const [name, inner] of Object.entries(properties))
      if (name in fields) out.push(...problems(fields[name], inner, `${at}.${name}`));
  return out;
}

const check = (value: unknown, name: string) => problems(value, DEFS[name] as Schema, name).slice(0, 12);

const FILES = import.meta.glob<unknown>("../../fixtures/report/*.json", { eager: true, import: "default" });

describe("example data has the contract's shape", () => {
  it.each(Object.entries(FILES))("%s", (path, value) => {
    expect(check(value, path.endsWith("-questions.json") ? "report_questions" : "report")).toEqual([]);
  });

  it.each(ALONE.flatMap((run) => [[run, "measured"] as const, [run, "fixture"] as const]))(
    "%s, %s data",
    (run, data) => {
      const { report, questions } = alone(run, data);
      expect(check(report, "report")).toEqual([]);
      expect(check({ group: "all", total: questions.length, items: questions }, "report_questions")).toEqual(
        [],
      );
    },
  );

  it("notices a field the contract doesn't have", () => {
    const { report } = alone("alone", "measured");
    const run = { ...report.run, live_release_id: "r" };
    expect(check({ ...report, run }, "report")).toEqual([
      "report.run: has live_release_id, which the contract doesn't",
    ]);
  });
});
