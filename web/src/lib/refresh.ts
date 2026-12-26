// Work goes on at the server: while something is unfinished, the screen reads again.
import { useRouter } from "@tanstack/react-router";
import { useEffect } from "react";

export function useWhile(unfinished: boolean, every = 2000) {
  const router = useRouter();
  useEffect(() => {
    if (!unfinished) return;
    const timer = setInterval(() => void router.invalidate(), every);
    return () => clearInterval(timer);
  }, [unfinished, every, router]);
}
