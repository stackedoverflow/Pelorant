import { useRouter } from "@tanstack/react-router";
import { useState } from "react";
import { signIn } from "../lib/api";
import { forgetAll } from "./session";

export default function SignIn() {
  const router = useRouter();
  const [wrong, setWrong] = useState<string>();
  const [waiting, setWaiting] = useState(false);
  return (
    <main className="signin">
      <p className="wordmark">Pelorant</p>
      <h1>Sign in</h1>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          setWaiting(true);
          setWrong(undefined);
          forgetAll();
          signIn(String(form.get("email")), String(form.get("password")))
            .then(() => {
              router.clearCache();
              const next = new URLSearchParams(location.search).get("next");
              // Only a path on this site: an address in the link must not send anyone elsewhere.
              router.history.push(next?.startsWith("/") && !next.startsWith("//") ? next : "/");
            })
            .catch((error: Error) => {
              setWrong(error.message);
              setWaiting(false);
            });
        }}
      >
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {wrong && (
          <p className="wrong" role="alert">
            {wrong}
          </p>
        )}
        <button type="submit" className="button primary" aria-disabled={waiting}>
          {waiting ? "Signing in" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
