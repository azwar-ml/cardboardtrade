import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { buyerPortal } from "@/lib/trade/buyer-portal";

export const metadata = {
  title: "Set your password · Cardboard Package",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

const validToken = (value: string) => /^[A-Za-z0-9_-]{43}$/.test(value);

async function setup(token: string, form: FormData) {
  "use server";
  if (!validToken(token)) notFound();
  const password = String(form.get("password") ?? "");
  const confirmation = String(form.get("confirmation") ?? "");
  if (password.length < 12 || password.length > 128 || password !== confirmation) {
    redirect(`/buyer/setup?token=${token}&error=password`);
  }
  const response = await buyerPortal("/setup", "POST", { token, password }).catch(() => null);
  if (response?.ok) redirect("/login?account=buyer&ready=1");
  if (!response || response.status >= 500 || response.status === 429) redirect(`/buyer/setup?token=${token}&error=retry`);
  redirect("/buyer/setup?error=link");
}

export default async function BuyerSetupPage({ searchParams }: {
  searchParams: Promise<{ token?: string; error?: string }>;
}) {
  const { token, error } = await searchParams;
  if (typeof token !== "string" || !validToken(token)) {
    if (error !== "link") notFound();
    return <main id="main" className="wrap py-24">
      <h1 className="text-3xl">This invitation is unavailable</h1>
      <p className="mt-4">Ask your account manager for help setting up access.</p>
      <Link className="mt-4 inline-block underline" href="/login?account=buyer">Sign in</Link>
    </main>;
  }
  return <main id="main" className="grid min-h-screen place-items-center bg-bone px-4">
    <form action={setup.bind(null, token)} className="grid w-full max-w-sm gap-4 rounded-lg border border-line bg-paper p-8">
      <h1 className="text-2xl">Set your password</h1>
      <label className="grid gap-1">Password<input type="password" name="password" autoComplete="new-password" minLength={12} maxLength={128} required className="field" /></label>
      <label className="grid gap-1">Confirm password<input type="password" name="confirmation" autoComplete="new-password" minLength={12} maxLength={128} required className="field" /></label>
      {error === "password" && <p role="alert">Use at least 12 characters and enter the same password twice.</p>}
      {error === "retry" && <p role="alert">Try again in a few minutes.</p>}
      <button className="btn btn-ink">Set password</button>
    </form>
  </main>;
}
