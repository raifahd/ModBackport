"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button, buttonClass } from "@/components/ui/button";
import { api, ApiError, message, type Account } from "@/lib/api";

export function Settings() {
  const router = useRouter();
  const [account, setAccount] = useState<Account>();
  const [error, setError] = useState("");
  const [anonymous, setAnonymous] = useState(false);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    void api<Account>("/account").then(setAccount).catch((failure) => {
      if (failure instanceof ApiError && failure.status === 401) setAnonymous(true);
      else setError(message(failure));
    });
  }, []);

  async function signOut() {
    setPending(true);
    try {
      await api("/auth/logout", { method: "POST" });
      router.replace("/login");
    } catch (failure) {
      setError(message(failure));
      setPending(false);
    }
  }

  if (anonymous) return <Link href="/login" className={buttonClass()}>Sign in</Link>;
  return <section className="panel stack">
    {error && <p role="alert" className="alert">{error}</p>}
    {account ? <>
      <dl><dt>Email address</dt><dd>{account.email}</dd><dt>Account created</dt><dd>{new Date(account.created_at).toLocaleDateString()}</dd></dl>
      <div className="actions"><Button variant="secondary" disabled={pending} onClick={signOut}>{pending ? "Signing out…" : "Sign out"}</Button><Link className="text-link" href="/dashboard">Manage uploads</Link></div>
    </> : !error && <p role="status">Loading account…</p>}
  </section>;
}
