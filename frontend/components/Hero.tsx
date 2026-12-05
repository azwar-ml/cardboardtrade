"use client";
import { motion, useReducedMotion } from "motion/react";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { hero, promise } from "@/lib/content";

const ease = [0.22, 1, 0.36, 1] as const;

export default function Hero() {
  const reduce = useReducedMotion();

  const rise = (d: number) => ({ initial: { opacity: 0, y: 20 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.8, delay: d, ease } });

  return (
    <section id="top" className="relative isolate overflow-hidden bg-ink text-white">
      <video
        className="absolute inset-0 -z-20 size-full object-cover"
        src="/video/hero-reel.mp4"
        poster="/video/hero-poster.jpg"
        autoPlay={!reduce}
        muted
        loop
        playsInline
        preload="auto"
        aria-hidden="true"
      />
      <div className="absolute inset-0 -z-10 bg-ink/55" />
      <div className="absolute inset-0 -z-10 bg-[linear-gradient(90deg,rgba(14,16,19,.85)_0%,rgba(14,16,19,.35)_60%,rgba(14,16,19,.2)_100%)]" />
      <div className="absolute inset-x-0 bottom-0 -z-10 h-1/2 bg-gradient-to-t from-ink to-transparent" />

      <div className="wrap flex min-h-[100svh] flex-col justify-end pb-10 pt-32">
        <motion.p {...rise(0)} className="label-mono text-white/60">
          <span className="mr-2 inline-block size-1.5 translate-y-[-1px] rounded-full bg-accent align-middle" />
          {hero.eyebrow}
        </motion.p>
        <motion.h1 {...rise(0.08)} className="mt-6 max-w-[14ch] text-[clamp(3rem,8vw,7.5rem)] leading-[1.05] tracking-[-0.025em]">
          {hero.title}
        </motion.h1>

        <div className="mt-10 grid gap-8 md:grid-cols-12 md:items-end">
          <motion.p {...rise(0.16)} className="max-w-xl text-lg leading-relaxed text-white/75 md:col-span-6">
            {hero.body}
          </motion.p>
          <motion.div {...rise(0.24)} className="flex flex-wrap gap-3 md:col-span-6 md:justify-end">
            <Link href="/catalog" className="btn btn-accent">Browse catalog <ArrowRight className="arrow size-4" strokeWidth={1.75} /></Link>
            <a href="#contact" data-subject="Buying request" className="btn btn-light">Request a quote</a>
          </motion.div>
        </div>

        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 1, delay: 0.5 }} className="rule-dark mt-12 grid grid-cols-2 gap-6 pt-6 md:grid-cols-3">
          {promise.map((p) => (
            <div key={p.label}>
              <p className="font-display text-3xl tabular-nums tracking-[-0.03em]">{p.value}</p>
              <p className="label-mono mt-1 text-white/50">{p.label}</p>
            </div>
          ))}
        </motion.div>
      </div>

    </section>
  );
}
