"use client";

import { useEffect, useRef } from "react";

export default function Waveform({
  levelsRef,
  w,
  h,
  bars,
  color = "#D7182A",
  gap = 4,
}: {
  levelsRef: React.RefObject<Uint8Array<ArrayBuffer>>;
  w: number;
  h: number;
  bars: number;
  color?: string;
  gap?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let raf = 0;
    const draw = () => {
      const c = ref.current;
      const lv = levelsRef.current;
      if (c && lv) {
        const g = c.getContext("2d");
        if (g) {
          g.clearRect(0, 0, w, h);
          const bw = (w - gap * (bars - 1)) / bars;
          g.fillStyle = color;
          for (let i = 0; i < bars; i++) {
            // mirror the spectrum so the loudest bands sit in the middle, like a phone-line meter
            const mid = Math.abs(i - (bars - 1) / 2) / (bars / 2);
            const v = lv[Math.floor(mid * 40)] / 255;
            const bh = Math.max(3, Math.min(h, v * h * 1.1));
            g.fillRect(Math.round(i * (bw + gap)), Math.round((h - bh) / 2), Math.max(1, Math.round(bw)), Math.round(bh));
          }
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [levelsRef, w, h, bars, color, gap]);
  return <canvas ref={ref} width={w} height={h} style={{ width: w, height: h, display: "block" }} />;
}
