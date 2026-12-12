// HNN on-air graphics package. One 1920x1080 stage, scaled to fit, letterboxed in black.
// Geometry: title-safe margin 96px. Ticker 1012-1080, strap 840-984, boxes 172-792.
export const STYLES = `
.bc-root{position:fixed;inset:0;background:#000;overflow:hidden;z-index:9999;color:#fff;cursor:none;
  --fc:var(--font-barlow-condensed),"Arial Narrow",sans-serif;--fs:var(--font-barlow),Arial,sans-serif;--fm:var(--font-jetbrains),ui-monospace,monospace;
  --red:#D7182A;--navy:#0B1F44;--deep:#050E22;--ink2:#B7C3DC;--ink3:#7D8DB0;
  --out:cubic-bezier(.16,1,.3,1);--in:cubic-bezier(.7,0,.84,0);
  font-family:var(--fs);-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}
.bc-root *{box-sizing:border-box}
.bc-root ::selection{background:var(--red);color:#fff}
.bc-stage{position:absolute;left:50%;top:50%;width:1920px;height:1080px;overflow:hidden;transform-origin:center center;background:#07142E}

/* ---------- studio ---------- */
.bc-bg{position:absolute;inset:0;background:
  url(/files/assets/studio_bg.jpg) center/cover no-repeat,
  radial-gradient(60% 46% at 50% -6%,rgba(120,160,232,.24),rgba(120,160,232,0) 72%),
  radial-gradient(22% 40% at 14% 0%,rgba(255,255,255,.07),rgba(255,255,255,0) 80%),
  radial-gradient(22% 40% at 86% 0%,rgba(255,255,255,.07),rgba(255,255,255,0) 80%),
  linear-gradient(180deg,rgba(0,0,0,0) 76%,rgba(150,180,240,.10) 76%,rgba(150,180,240,.10) calc(76% + 1px),rgba(0,0,0,.28) calc(76% + 1px),rgba(0,0,0,.62) 100%),
  repeating-linear-gradient(90deg,rgba(255,255,255,.04) 0 2px,rgba(0,0,0,0) 2px 240px),
  repeating-linear-gradient(180deg,rgba(255,255,255,.028) 0 2px,rgba(0,0,0,0) 2px 135px),
  linear-gradient(180deg,#10295A 0%,#0B1F44 42%,#081833 76%,#040B1C 100%)}
.bc-vignette{position:absolute;inset:0;pointer-events:none;background:radial-gradient(130% 95% at 50% 42%,rgba(0,0,0,0) 58%,rgba(0,0,0,.5) 100%)}

/* ---------- screen bug ---------- */
.bc-bug{position:absolute;left:96px;top:54px;height:88px;display:flex;z-index:8;box-shadow:0 10px 30px rgba(0,0,0,.35)}
.bc-mark{background:var(--red);color:#fff;display:flex;align-items:center;justify-content:center;font:900 68px/1 var(--fc);letter-spacing:-.01em;width:136px}
.bc-bug-side{display:flex;flex-direction:column}
.bc-bug-live{height:44px;background:#fff;color:var(--navy);display:flex;align-items:center;gap:12px;padding:0 20px;font:800 30px/1 var(--fc);letter-spacing:.08em}
.bc-lamp{width:14px;height:14px;border-radius:50%;background:var(--red);flex:none}
.bc-bug-live .bc-lamp{animation:bc-tally 1.2s ease-in-out infinite}
@keyframes bc-tally{0%,100%{opacity:1}50%{opacity:.3}}
.bc-bug-clock{height:44px;background:var(--navy);display:flex;align-items:center;justify-content:flex-end;gap:10px;padding:0 20px;font:700 30px/1 var(--fc);letter-spacing:.02em}
.bc-bug-clock span{font-size:18px;color:var(--ink2);letter-spacing:.14em}

/* ---------- top-right flags ---------- */
.bc-flags{position:absolute;right:96px;top:54px;display:flex;flex-direction:row;align-items:flex-start;gap:12px;z-index:8}
.bc-satire{height:88px;padding:0 30px;background:var(--deep);outline:4px solid #fff;outline-offset:-4px;display:flex;flex-direction:column;align-items:center;justify-content:center;box-shadow:0 10px 30px rgba(0,0,0,.35);animation:bc-wipe-in .6s var(--out) both}
.bc-satire b{font:900 56px/1 var(--fc);letter-spacing:.1em}
.bc-satire span{font:700 16px/1 var(--fc);letter-spacing:.28em;color:var(--ink2);margin-top:4px}
.bc-recorded{height:44px;padding:0 20px;background:#fff;color:var(--navy);display:flex;align-items:center;gap:12px;font:800 26px/1 var(--fc);letter-spacing:.1em;box-shadow:0 10px 30px rgba(0,0,0,.35)}
.bc-recorded i{width:14px;height:14px;background:var(--navy);flex:none}

/* ---------- double box ---------- */
.bc-box{position:absolute;top:172px;height:620px;overflow:hidden;background:#040B1C;box-shadow:0 26px 60px rgba(0,0,0,.5),inset 0 0 0 2px rgba(255,255,255,.12);z-index:2}
.bc-anchor{left:96px;width:620px}
.bc-visual{left:736px;width:1088px}

.bc-anchor-set{position:absolute;inset:0;background:
  radial-gradient(55% 45% at 50% 30%,rgba(120,160,232,.28),rgba(120,160,232,0) 75%),
  repeating-linear-gradient(90deg,rgba(255,255,255,.05) 0 2px,rgba(0,0,0,0) 2px 124px),
  linear-gradient(180deg,#14305F 0%,#0B1F44 60%,#07142E 100%)}
.bc-portrait{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;animation:bc-breathe 7s ease-in-out infinite;transform-origin:50% 85%}
@keyframes bc-breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.02) translateY(-3px)}}
.bc-voice{position:absolute;left:50px;top:206px}
.bc-umd{position:absolute;left:0;right:0;bottom:0;z-index:3;height:48px;background:var(--navy);display:flex;align-items:center;justify-content:space-between;padding:0 18px 0 0}
.bc-umd b{height:48px;display:flex;align-items:center;padding:0 18px;background:#fff;color:var(--navy);font:800 24px/1 var(--fc);letter-spacing:.1em}
.bc-umd span{font:600 20px/1 var(--fc);letter-spacing:.16em;color:var(--ink2);margin-left:16px;margin-right:auto}

.bc-credit{position:absolute;right:0;top:0;height:40px;display:flex;align-items:center;padding:0 16px;background:var(--navy);font:700 22px/1 var(--fc);letter-spacing:.14em;color:var(--ink2);z-index:3}
.bc-locator{position:absolute;left:0;top:0;height:40px;display:flex;align-items:center;padding:0 16px;background:var(--navy);font:700 22px/1 var(--fc);letter-spacing:.14em;z-index:3}

.bc-visuals{position:absolute;inset:0;overflow:hidden;transition:filter .6s var(--out)}
.bc-visual-empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:
  radial-gradient(60% 60% at 70% 30%,rgba(120,160,232,.18),rgba(120,160,232,0) 75%),
  repeating-linear-gradient(90deg,rgba(255,255,255,.035) 0 2px,rgba(0,0,0,0) 2px 136px),
  repeating-linear-gradient(180deg,rgba(255,255,255,.035) 0 2px,rgba(0,0,0,0) 2px 136px),
  linear-gradient(160deg,#10295A,#07142E 70%)}
.bc-visual-empty span{font:900 320px/1 var(--fc);color:rgba(255,255,255,.05);letter-spacing:-.01em}
.bc-visuals img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.bc-kb-a{animation:bc-kba 12s ease-out forwards}
.bc-kb-b{animation:bc-kbb 12s ease-out forwards}
@keyframes bc-kba{from{transform:scale(1.04) translate(0,0)}to{transform:scale(1.2) translate(-2.5%,-2%)}}
@keyframes bc-kbb{from{transform:scale(1.18) translate(-2%,1%)}to{transform:scale(1.05) translate(1.5%,-1%)}}
.bc-fadein{opacity:0}
.bc-visuals img.bc-fadein.bc-kb-a{animation:bc-kba 12s ease-out forwards,bc-fi 1.2s ease forwards}
.bc-visuals img.bc-fadein.bc-kb-b{animation:bc-kbb 12s ease-out forwards,bc-fi 1.2s ease forwards}
.bc-visuals img.bc-fadeout.bc-kb-a{animation:bc-kba 12s ease-out forwards,bc-fo 1.2s ease forwards}
.bc-visuals img.bc-fadeout.bc-kb-b{animation:bc-kbb 12s ease-out forwards,bc-fo 1.2s ease forwards}
@keyframes bc-fi{from{opacity:0}to{opacity:1}}
@keyframes bc-fo{from{opacity:1}to{opacity:0}}

/* ---------- wipes (the one motion language) ---------- */
@keyframes bc-wipe-in{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes bc-wipe-out{from{clip-path:inset(0 0 0 0)}to{clip-path:inset(0 100% 0 0)}}
@keyframes bc-wipe-up{from{clip-path:inset(100% 0 0 0)}to{clip-path:inset(0 0 0 0)}}

/* ---------- on the line ---------- */
.bc-call{position:absolute;left:40px;right:40px;top:40px;z-index:4;box-shadow:0 24px 60px rgba(0,0,0,.55)}
.bc-call-head{display:flex;height:56px;animation:bc-wipe-in .55s var(--out) both}
.bc-call-tag{display:flex;align-items:center;gap:14px;padding:0 22px;background:var(--red);font:800 32px/1 var(--fc);letter-spacing:.08em}
.bc-call-tag svg{width:26px;height:26px;flex:none}
.bc-call-time{display:flex;align-items:center;gap:14px;padding:0 18px;background:var(--deep);font:600 24px/1 var(--fm);color:#fff}
.bc-call-time span{font:700 22px/1 var(--fc);letter-spacing:.14em;color:var(--ink2)}
.bc-call-body{background:var(--navy);padding:24px 30px 26px;animation:bc-wipe-in .65s .08s var(--out) both}
.bc-call-name{font:800 62px/1 var(--fc);text-transform:uppercase;letter-spacing:.01em}
.bc-call-team{font:500 28px/1.2 var(--fs);color:var(--ink2);margin-top:6px}
.bc-call-wave{margin-top:20px}
.bc-quote{background:#fff;color:var(--navy);padding:22px 30px 22px;animation:bc-wipe-in .7s .2s var(--out) both}
.bc-quote p{margin:0;font:600 32px/1.3 var(--fs);display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;text-wrap:pretty}
.bc-quote cite{display:block;margin-top:10px;font:800 20px/1 var(--fc);letter-spacing:.14em;color:var(--red);font-style:normal}

/* ---------- closed captions ---------- */
.bc-cc{position:absolute;left:756px;width:1048px;bottom:352px;z-index:7;text-align:center}
.bc-cc p{margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font:600 38px/1.34 var(--fs)}
.bc-cc span{background:rgba(0,0,0,.8);color:#fff;padding:3px 16px;-webkit-box-decoration-break:clone;box-decoration-break:clone}

/* ---------- lower third ---------- */
.bc-lt{position:absolute;left:96px;width:1728px;top:840px;z-index:7;filter:drop-shadow(0 14px 28px rgba(0,0,0,.45))}
.bc-lt-t1{display:flex;height:92px}
.bc-lt-kick{display:flex;align-items:center;padding:0 28px;background:var(--red);color:#fff;font:900 46px/1 var(--fc);letter-spacing:.06em;flex:none;animation:bc-wipe-in .45s var(--out) both}
.bc-lt-head{flex:1;min-width:0;display:flex;align-items:center;padding:0 30px;background:#fff;color:var(--navy);font-family:var(--fc);font-weight:800;line-height:1;text-transform:uppercase;letter-spacing:.005em;white-space:nowrap;overflow:hidden;animation:bc-wipe-in .8s .1s var(--out) both}
.bc-lt-head span{overflow:hidden;text-overflow:ellipsis}
.bc-lt-t2{display:flex;align-items:center;height:52px;background:var(--navy);padding:0 24px 0 28px;gap:18px;white-space:nowrap;animation:bc-wipe-in .8s .26s var(--out) both}
.bc-lt-t2 b{font:700 30px/1 var(--fc);letter-spacing:.06em;text-transform:uppercase}
.bc-lt-t2 i{width:2px;height:26px;background:var(--red);flex:none}
.bc-lt-t2 span{font:500 26px/1 var(--fs);color:var(--ink2);overflow:hidden;text-overflow:ellipsis}
.bc-lt-end{margin-left:auto;display:flex;align-items:center;gap:18px;flex:none}
.bc-lt-end em{height:30px;display:flex;align-items:center;padding:0 12px;background:#fff;color:var(--navy);font:800 20px/1 var(--fc);letter-spacing:.12em;font-style:normal}
.bc-lt-t2 code{font:600 18px/1 var(--fm);color:var(--ink2);letter-spacing:.04em}
.bc-lt-out .bc-lt-t2{animation:bc-wipe-out .32s var(--in) both}
.bc-lt-out .bc-lt-head{animation:bc-wipe-out .32s .08s var(--in) both}
.bc-lt-out .bc-lt-kick{animation:bc-wipe-out .26s .2s var(--in) both}

/* ---------- ticker ---------- */
.bc-tk{position:absolute;left:0;bottom:0;width:1920px;height:68px;background:var(--navy);border-top:3px solid var(--red);display:flex;z-index:9}
.bc-tk-tag{flex:none;padding-left:96px;display:flex;align-items:center;background:var(--red);font:900 32px/1 var(--fc);letter-spacing:.06em;padding-right:28px}
.bc-tk-clip{flex:1;overflow:hidden;display:flex;align-items:center}
.bc-tk-run{display:inline-flex;white-space:nowrap;animation:bc-crawl linear infinite;will-change:transform}
.bc-tk-item{display:inline-flex;align-items:center;font:600 36px/1 var(--fc);letter-spacing:.03em;text-transform:uppercase;padding-left:30px}
.bc-tk-item i{display:inline-block;width:10px;height:10px;background:var(--red);margin-left:30px}
@keyframes bc-crawl{from{transform:translateX(0)}to{transform:translateX(-50%)}}

/* ---------- coming up: rundown ---------- */
.bc-rundown{position:absolute;inset:0;z-index:5;background:
  radial-gradient(60% 50% at 70% 0%,rgba(120,160,232,.16),rgba(120,160,232,0) 75%),
  repeating-linear-gradient(90deg,rgba(255,255,255,.03) 0 2px,rgba(0,0,0,0) 2px 240px),
  linear-gradient(180deg,#0C2149,#07142E 70%,#040B1C)}
.bc-rd-ident{position:absolute;left:96px;top:300px;width:480px}
.bc-rd-mark{width:300px;height:300px;background:var(--red);display:flex;align-items:center;justify-content:center;font:900 168px/1 var(--fc);letter-spacing:-.02em}
.bc-rd-name{margin-top:28px;font:800 40px/1.05 var(--fc);letter-spacing:.06em}
.bc-rd-loc{margin-top:12px;font:500 26px/1.3 var(--fs);color:var(--ink2)}
.bc-rd{position:absolute;left:672px;right:96px;top:196px}
.bc-rd h2{margin:0 0 34px;font:900 84px/1 var(--fc);letter-spacing:.01em}
.bc-rd-row{display:flex;height:84px;margin-bottom:12px;animation:bc-wipe-in .7s var(--out) both}
.bc-rd-row:nth-child(2){animation-delay:.06s}.bc-rd-row:nth-child(3){animation-delay:.12s}.bc-rd-row:nth-child(4){animation-delay:.18s}.bc-rd-row:nth-child(5){animation-delay:.24s}.bc-rd-row:nth-child(6){animation-delay:.3s}
.bc-rd-kick{flex:none;width:200px;display:flex;align-items:center;padding:0 22px;background:var(--red);font:900 30px/1 var(--fc);letter-spacing:.06em}
.bc-rd-head{flex:1;min-width:0;display:flex;align-items:center;gap:20px;padding:0 26px;background:#13294F;font:700 34px/1 var(--fc);text-transform:uppercase;letter-spacing:.01em;transition:background-color .5s var(--out),color .5s var(--out)}
.bc-rd-head span{flex:1;min-width:0;overflow:hidden;white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;font-size:30px;line-height:1.02;text-wrap:balance}
.bc-rd-head code{font:600 18px/1 var(--fm);color:var(--ink2);transition:color .5s var(--out)}
.bc-rd-row.on .bc-rd-head{background:#fff;color:var(--navy)}
.bc-rd-row.on .bc-rd-head code{color:var(--navy)}
.bc-rd-empty{font:500 38px/1.35 var(--fs);color:var(--ink2);max-width:28ch}

/* ---------- bumper ident ---------- */
.bc-bumper{position:absolute;inset:0;z-index:20;background:#07142E;overflow:hidden}
.bc-bp-panel{position:absolute;left:0;top:0;bottom:0;width:760px;background:var(--red);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;animation:bc-wipe-in .55s var(--out) both}
.bc-bp-panel b{font:900 300px/1 var(--fc);letter-spacing:-.02em;animation:bc-settle 2.4s var(--out) both}
.bc-bp-panel span{font:900 96px/1 var(--fc);letter-spacing:.06em}
@keyframes bc-settle{from{transform:scale(1.08)}to{transform:scale(1)}}
.bc-bp-copy{position:absolute;left:856px;right:96px;top:50%;transform:translateY(-50%)}
.bc-bp-head{margin-top:30px;font:800 76px/1.02 var(--fc);text-transform:uppercase;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden;animation:bc-wipe-in .8s .4s var(--out) both;text-wrap:balance}
.bc-bp-rule{margin-top:36px;height:4px;width:240px;background:var(--red);animation:bc-wipe-in .6s .7s var(--out) both}

/* ---------- breaking slam ---------- */
.bc-breaking{position:absolute;inset:0;z-index:30;background:var(--deep);overflow:hidden}
.bc-brk-red{position:absolute;inset:0;background:var(--red);animation:bc-wipe-in .32s var(--out) both}
.bc-brk-mark{position:absolute;left:96px;top:54px;width:136px;height:88px;background:#fff;color:var(--red);display:flex;align-items:center;justify-content:center;font:900 68px/1 var(--fc);animation:bc-wipe-in .4s .2s var(--out) both}
.bc-brk-title{position:absolute;left:96px;right:96px;top:250px;animation:bc-wipe-in .7s .3s var(--out) both}
.bc-brk-title b{display:block;font:900 300px/.84 var(--fc);letter-spacing:-.015em;text-transform:uppercase}
.bc-brk-rule{position:absolute;left:96px;right:96px;top:228px;height:8px;background:#fff;animation:bc-wipe-in .5s .15s var(--out) both}
.bc-brk-strap{position:absolute;left:96px;right:96px;bottom:150px;min-height:120px;display:flex;align-items:center;padding:20px 36px;background:var(--navy);animation:bc-wipe-in .7s 1s var(--out) both}
.bc-brk-strap p{margin:0;font:800 64px/1.05 var(--fc);text-transform:uppercase;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}

/* ---------- intro ---------- */
.bc-intro{position:absolute;inset:0;background:#000;z-index:40}
.bc-intro video{width:100%;height:100%;object-fit:cover}

/* ---------- off-air slate ---------- */
.bc-gate{position:absolute;inset:0;z-index:100;cursor:pointer;background:
  repeating-linear-gradient(90deg,rgba(255,255,255,.025) 0 2px,rgba(0,0,0,0) 2px 240px),
  repeating-linear-gradient(180deg,rgba(255,255,255,.02) 0 2px,rgba(0,0,0,0) 2px 135px),
  radial-gradient(70% 60% at 50% 38%,#0E2552,#050E22 75%)}
.bc-root:has(.bc-gate){cursor:default}
.bc-slate{position:absolute;left:50%;top:150px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center}
.bc-slate-mark{width:340px;height:220px;background:var(--red);display:flex;align-items:center;justify-content:center;font:900 190px/1 var(--fc);letter-spacing:-.02em;box-shadow:0 30px 70px rgba(0,0,0,.5)}
.bc-slate-name{margin-top:30px;font:700 40px/1 var(--fc);letter-spacing:.24em;padding-left:.24em}
.bc-slate-state{margin-top:92px;display:flex;align-items:center;gap:26px;font:900 132px/1 var(--fc);letter-spacing:.06em}
.bc-slate-state .bc-lamp{width:30px;height:30px;background:#F2A900}
.bc-slate-meta{margin-top:26px;display:flex;gap:44px;font:700 26px/1 var(--fc);letter-spacing:.14em;color:var(--ink2)}
.bc-slate-meta span+span{padding-left:44px;border-left:1px solid #1F3A6B}
.bc-golive{margin-top:64px;display:flex;align-items:center;gap:18px;height:96px;padding:0 56px;border:0;background:#fff;color:var(--navy);font:900 48px/1 var(--fc);letter-spacing:.12em;cursor:pointer;transition:background-color .25s var(--out),color .25s var(--out);box-shadow:0 20px 50px rgba(0,0,0,.45)}
.bc-golive .bc-lamp{width:20px;height:20px;border-radius:0}
.bc-golive:hover{background:var(--red);color:#fff}
.bc-golive:hover .bc-lamp{background:#fff}
.bc-golive:focus-visible{outline:3px solid #fff;outline-offset:6px}
.bc-slate-keys{position:absolute;left:96px;right:96px;bottom:60px;display:flex;justify-content:center;gap:40px;font:500 22px/1 var(--fs);color:var(--ink3)}
.bc-slate-keys span{display:flex;align-items:center;gap:12px}
.bc-slate-keys kbd{min-width:40px;height:36px;padding:0 10px;display:inline-flex;align-items:center;justify-content:center;border:1px solid #1F3A6B;background:#07142E;color:#fff;font:600 18px/1 var(--fm)}
.bc-slate-clock{position:absolute;right:96px;top:62px;font:600 28px/1 var(--fm);color:var(--ink2)}

/* headless capture (autoplay=1): land every entrance on its final frame */
.bc-capture .bc-stage *:not(.bc-tk-run):not(img){animation:none!important}

/* ---------- operator notices ---------- */
.bc-paused{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:flex;align-items:center;gap:24px;padding:28px 60px;background:var(--deep);outline:3px solid #fff;outline-offset:-3px;font:900 96px/1 var(--fc);letter-spacing:.12em;z-index:60;box-shadow:0 30px 70px rgba(0,0,0,.6)}
.bc-paused .bc-lamp{width:26px;height:26px;background:#F2A900;border-radius:0}
.bc-toast{position:absolute;left:96px;top:160px;height:48px;display:flex;align-items:center;padding:0 20px;background:#fff;color:var(--navy);font:800 28px/1 var(--fc);letter-spacing:.14em;z-index:60;animation:bc-wipe-in .35s var(--out) both}
`;
