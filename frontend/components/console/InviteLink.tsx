"use client";

import { useActionState, type ReactNode } from "react";

export type InviteState = { url?: string; error?: string };

export default function InviteLink({ action, linkLabel, children }: {
  linkLabel: string;
  children?: ReactNode;
  action: (previous: InviteState, form: FormData) => Promise<InviteState>;
}) {
  const [state, issue, pending] = useActionState(action, {});
  if (state.url) {
    return <div className="grid gap-2">
      <p role="status" className="text-sm">Invitation ready. Share this one-time link privately with the account holder.</p>
      <label className="grid gap-1 text-sm">{linkLabel}
        <input className="field" value={state.url} readOnly onFocus={(event) => event.currentTarget.select()} />
      </label>
    </div>;
  }
  return <form action={issue} className="grid justify-items-start gap-2">
    {children}
    <button className="btn btn-line !h-9 !px-3" disabled={pending}>Create invitation link</button>
    {state.error && <p role="alert" className="text-sm text-accent-deep">{state.error}</p>}
  </form>;
}
