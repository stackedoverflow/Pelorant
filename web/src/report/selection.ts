import { ALL } from "../lib/series";
import type { Change, Questions } from "../lib/types";
import { type LostKey, lostKey } from "../lib/words";

/** What the question panel shows. It lives in the address, so it can be shared. */
export interface Selection {
  row: string;
  q?: string | undefined;
  lost?: LostKey | undefined;
  change?: Change | undefined;
}

export const ORDER: Change[] = ["introduced", "still_failing", "fixed", "still_right", "not_compared"];

export function listed(questions: Questions, { row, lost, change }: Selection) {
  const all = row === ALL ? questions.items : questions.items.filter((q) => q.groups.includes(row));
  const kept = all.filter((q) => (!lost || lostKey(q) === lost) && (!change || q.change === change));
  return { all, shown: ORDER.flatMap((c) => kept.filter((q) => q.change === c)) };
}
