"use client";

import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";

export default function QrPage() {
  const [url, setUrl] = useState("");

  useEffect(() => {
    // Prefer the backend's PUBLIC_BASE_URL (tunnel); else whatever host this page is served on.
    fetch("/api/config/public")
      .then((r) => r.json())
      .then((c) => {
        const fromBackend: string = c.public_base_url || "";
        setUrl(fromBackend && !fromBackend.includes("localhost") ? `${fromBackend}/tip` : `${location.origin}/tip`);
      })
      .catch(() => setUrl(`${location.origin}/tip`));
  }, []);

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-[4vh] bg-desk p-8 text-ink">
      <div className="flex items-stretch">
        <span className="flex items-center bg-onair px-5 font-display text-[clamp(48px,7vh,80px)] leading-none font-black text-white">HNN</span>
        <span className="flex items-center gap-3 bg-black px-5 font-display text-[clamp(22px,3.4vh,38px)] font-bold tracking-[0.1em] uppercase">
          <span aria-hidden className="size-4 animate-tally rounded-full bg-preview" />
          Tip line: live
        </span>
      </div>
      <div className="rounded-[4px] bg-white p-[3vh]">
        {url ? (
          <QRCodeSVG value={url} size={512} fgColor="#07142e" className="h-[52vh] w-[52vh]" />
        ) : (
          <div className="h-[52vh] w-[52vh]" />
        )}
      </div>
      <h1 className="text-center font-display text-[clamp(32px,5.4vh,60px)] leading-none font-black uppercase">
        Got a story? Scan to tip the newsroom.
      </h1>
      <code className="font-mono text-[clamp(14px,2vh,22px)] text-ink-2">{url}</code>
    </main>
  );
}
