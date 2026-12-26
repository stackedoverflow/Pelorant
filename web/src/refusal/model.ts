// What a refusal line would have done, read from the stored counts and points. The screen only ever
// shows a line the server counted: nothing between two of them is worked out here.
import type { RefusalLine } from "../../../contracts/api";

export type Point = RefusalLine["points"][number];
/** A line the server counted. Only the counts "as tested" can be without one. */
export type Counted = RefusalLine["now"] & { line: number };

/** A line refuses what scores under it, so a place between two scores does what the higher one does. */
export function indexAt(lines: Pick<RefusalLine["now"], "line">[], score: number): number {
  const at = lines.findIndex((l) => (l.line ?? 0) >= score);
  return at === -1 ? lines.length - 1 : at;
}

/** Where the screen opens: the suggestion, or the line the run had. */
export function startAt(data: RefusalLine): number {
  return indexAt(data.lines, data.suggested?.line ?? data.line_now ?? 0);
}

/** What a line changes against the run as tested: the questions it would newly refuse. */
export function changes(data: RefusalLine, line: number) {
  const refused = data.points.filter((p) => p.score < line && p.score >= (data.line_now ?? 0));
  return {
    /** A wrong or unfounded answer that would no longer be shown. */
    saved: refused.filter((p) => p.should_refuse && !p.right),
    /** A right answer that would be lost. */
    lost: refused.filter((p) => !p.should_refuse && p.right),
  };
}

/** Dots that share a place on the line are stacked, so each can be seen and opened. */
export function stacked(points: Point[], bins: number): { point: Point; level: number }[] {
  const height = new Map<number, number>();
  return [...points]
    .sort((a, b) => a.score - b.score)
    .map((point) => {
      const bin = Math.round((point.score / 1_000_000) * bins);
      const level = height.get(bin) ?? 0;
      height.set(bin, level + 1);
      return { point, level };
    });
}
