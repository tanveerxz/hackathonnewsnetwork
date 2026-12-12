"use client";

import { useEffect, useRef, type RefObject } from "react";

/** What the guest line is doing right now. Drives bar colour, never the audio itself. */
export type LineMode = "off" | "live" | "reporter" | "hold";

type Sample = { level: number; mode: LineMode };

const BAR = 3;
const GAP = 2;
const SAMPLE_MS = 48;

const COLOR = {
  live: "#ff3347",
  reporter: "#f2a900",
  hold: "#7d8db0",
  grid: "#1f3a6b",
  gridFaint: "#0f2247",
  head: "#f4f6fb",
};

/**
 * Scrolling level history of the guest microphone, newest at the right edge.
 * Red bars are the guest on air, amber ticks are reporter time (mic paused).
 */
export function Waveform({
  analyser,
  mode,
  className,
}: {
  analyser: RefObject<AnalyserNode | null>;
  mode: LineMode;
  className?: string;
}) {
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const modeRef = useRef<LineMode>(mode);
  const history = useRef<Sample[]>([]);

  useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;

    let w = 0;
    let h = 0;
    let raf = 0;
    let last = 0;
    let smooth = 0;
    let buf: Uint8Array<ArrayBuffer> | null = null;

    const resize = () => {
      const dpr = Math.min(3, window.devicePixelRatio || 1);
      const rect = el.getBoundingClientRect();
      w = Math.max(1, Math.floor(rect.width));
      h = Math.max(1, Math.floor(rect.height));
      el.width = Math.floor(w * dpr);
      el.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    };

    const level = (): number => {
      const a = analyser.current;
      if (!a) return 0;
      if (!buf || buf.length !== a.fftSize) buf = new Uint8Array(new ArrayBuffer(a.fftSize));
      a.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const v = (buf[i] - 128) / 128;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / buf.length);
      // Speech sits low on the RMS scale: lift it so a normal voice fills the monitor.
      return Math.min(1, Math.pow(rms * 5.5, 0.7));
    };

    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      const mid = Math.round(h / 2);

      // Graticule.
      ctx.fillStyle = COLOR.gridFaint;
      ctx.fillRect(0, Math.round(h * 0.25), w, 1);
      ctx.fillRect(0, Math.round(h * 0.75), w, 1);
      ctx.fillStyle = COLOR.grid;
      ctx.fillRect(0, mid, w, 1);
      for (let x = w - 1; x > 0; x -= 40) ctx.fillRect(x, mid - 4, 1, 9);

      const pitch = BAR + GAP;
      const headX = w - 10;
      const max = Math.ceil(headX / pitch);
      const hist = history.current;
      if (hist.length > max) hist.splice(0, hist.length - max);

      for (let i = 0; i < hist.length; i++) {
        const s = hist[hist.length - 1 - i];
        const x = headX - (i + 1) * pitch;
        if (s.mode === "live") {
          const bh = Math.max(3, s.level * (h - 18));
          ctx.fillStyle = COLOR.live;
          ctx.fillRect(x, mid - bh / 2, BAR, bh);
        } else if (s.mode === "reporter") {
          ctx.fillStyle = COLOR.reporter;
          ctx.fillRect(x, mid - 1, BAR, 3);
        } else if (s.mode === "hold") {
          ctx.fillStyle = COLOR.hold;
          ctx.fillRect(x, mid, BAR, 1);
        }
      }

      // Record head.
      if (modeRef.current !== "off") {
        ctx.fillStyle = modeRef.current === "live" ? COLOR.live : COLOR.head;
        ctx.fillRect(headX, 6, 1, h - 12);
      }
    };

    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      const m = modeRef.current;
      if (m === "off") return;
      if (m === "live") smooth = Math.max(level(), smooth * 0.82);
      if (now - last < SAMPLE_MS) return;
      last = now;
      history.current.push({ level: m === "live" ? smooth : 0, mode: m });
      draw();
    };

    resize();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    ro?.observe(el);
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      ro?.disconnect();
    };
  }, [analyser]);

  return <canvas ref={canvas} aria-hidden="true" className={className} />;
}
