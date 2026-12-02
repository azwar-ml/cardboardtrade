"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

/** A real button that re-runs the server load of the current page. Used by ErrorState. */
export default function RetryButton() {
  const router = useRouter();
  const [pending, start] = useTransition();
  return (
    <button type="button" className="btn btn-ink" disabled={pending} onClick={() => start(() => router.refresh())}>
      {pending ? "Retrying…" : "Retry"}
    </button>
  );
}
