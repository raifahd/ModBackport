"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { api, message } from "@/lib/api";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const registering = mode === "register";
  const label = registering ? "Create account" : "Sign in";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setPending(true);
    const values = Object.fromEntries(new FormData(event.currentTarget));
    try {
      await api(`/auth/${mode}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(values) });
      router.replace("/dashboard");
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(false);
    }
  }

  return <section className="auth panel">
    <h1>{label}</h1>
    <form className="form" onSubmit={submit}>
      <label className="field">Email address<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>
      <label className="field">Password<input name="password" type="password" autoComplete={registering ? "new-password" : "current-password"} required minLength={12} maxLength={128} aria-describedby={registering ? "password-help" : undefined} /></label>
      {registering && <p className="muted" id="password-help">Use at least 12 characters.</p>}
      {error && <p role="alert" className="alert">{error}</p>}
      <Button disabled={pending}>{pending ? "Please wait…" : label}</Button>
    </form>
    <Link className="text-link" href={registering ? "/login" : "/register"}>{registering ? "Already registered? Sign in" : "Create an account"}</Link>
  </section>;
}
