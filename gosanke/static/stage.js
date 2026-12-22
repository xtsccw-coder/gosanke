"use strict";
// 光轨：每位成员是一束光。横轴是时间，发言时光束展开，互评时交织，汇总时合流，反对时偏离主束。
// 深色主题按加色混合（合流成白），浅色主题按减色混合（合流成墨）。
window.Beam = (() => {
  const LIGHT = [[255,90,54],[24,214,128],[70,104,255],[226,72,210],[240,190,50],[40,196,232],[150,100,255]];
  const INK = [[238,78,40],[0,164,100],[52,84,232],[196,40,176],[204,150,0],[0,150,190],[118,70,220]];
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const ease = (t) => t * t * (3 - 2 * t);
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  // 每一幕按时长的平方根分宽度，幕内按真实起止时间排布。
  function arrange(model, W, H, pad) {
    const acts = model.acts.map((a) => {
      const t0 = Math.min(...a.items.map((i) => i.t0)), t1 = Math.max(...a.items.map((i) => i.t1));
      return { ...a, t0, t1, w: clamp(Math.sqrt(Math.max(1, t1 - t0)), 9, 34) };
    });
    const available = Math.max(1, W - pad.left - pad.right);
    const gap = Math.min(clamp(W * 0.016, 6, 26), available * 0.22 / Math.max(1, acts.length - 1));
    const total = acts.reduce((s, a) => s + a.w, 0) || 1;
    const unit = (available - gap * Math.max(0, acts.length - 1)) / total;
    const n = Math.max(1, model.members.length), room = H - pad.top - pad.bottom;
    const lane = new Map(model.members.map((m, i) => [m.id, pad.top + (i + 0.5) * room / n]));
    const mid = pad.top + room / 2;
    let x = pad.left;
    for (const a of acts) {
      a.x0 = x; a.x1 = x + a.w * unit; x = a.x1 + gap;
      const span = Math.max(1, a.t1 - a.t0);
      a.items = a.items.map((i) => {
        const p = a.x0 + (i.t0 - a.t0) / span * (a.x1 - a.x0), q = a.x0 + (i.t1 - a.t0) / span * (a.x1 - a.x0);
        const wide = Math.min(a.x1 - a.x0, Math.max(q - p, 16));
        const from = Math.min(p, a.x1 - wide);
        return { ...i, x0: from, x1: from + wide };
      });
    }
    return { acts, lane, mid, n, room, end: acts.length ? acts.at(-1).x1 : pad.left };
  }

  // 每位成员的走向：一串 [x, y] 关键点。
  function paths(model, L) {
    const { lane, mid } = L, out = new Map(model.members.map((m) => [m.id, [[0, lane.get(m.id)]]]));
    // 排在正中的成员没有上下之分，偏离时统一往下走一格，反对票才看得见。
    const part = (id, f) => {
      const off = lane.get(id) - mid;
      return mid + (Math.abs(off) < 4 ? L.room / L.n * 0.8 : off) * f;
    };
    L.acts.forEach((a, index) => {
      const w = a.x1 - a.x0, before = L.acts[index - 1];
      for (const m of model.members) {
        const id = m.id, keys = out.get(id), last = keys.at(-1)[1];
        const own = a.items.filter((i) => i.member === id);
        if (a.kind === "propose" || a.kind === "critique") {
          keys.push([a.x0, lane.get(id)], [a.x1, lane.get(id)]);
        } else if (a.kind === "synth") {
          const lead = a.items.find((i) => i.phase === "synthesize") || a.items[0];
          if (before?.kind === "synth") keys.push([a.x0 + w * 0.08, Math.abs(lane.get(id) - mid) < 4 ? mid : part(id, 0.5)]); else keys.push([a.x0, last]);
          keys.push([a.x0 + Math.min(w, Math.max(Math.min(10, w * 0.4), (lead.x1 - a.x0) * 0.86)), mid]);
          const vote = own.find((i) => i.phase === "vote");
          if (vote && vote.x1 > keys.at(-1)[0]) {
            const f = vote.ok === false ? 0 : vote.vote === 'dissent' ? 0.62 : vote.vote === 'amend' ? 0.24 : 0;
            keys.push([Math.max(vote.x0, keys.at(-1)[0] + 1), mid], [vote.x0 + (vote.x1 - vote.x0) * 0.7, part(id, f)], [a.x1 + 2, part(id, f)]);
          }
        } else if (a.kind === "task") {
          const run = a.items.find((i) => i.phase === "execute"), check = a.items.find((i) => i.phase === "review");
          keys.push([a.x0, last]);
          if (run?.member === id) keys.push([a.x0 + w * 0.12, lane.get(id)], [a.x1 - w * 0.12, lane.get(id)]);
          else if (check?.member === id && run) {
            const target = lane.get(run.member), side = Math.sign(lane.get(id) - target) || 1;
            keys.push([Math.max(a.x0 + 1, check.x0 - 2), mid], [check.x0 + (check.x1 - check.x0) * 0.4, target + side * 12],
              [a.x1 - w * 0.08, target + side * 12]);
          }
          keys.push([a.x1 + 4, mid]);
        } else keys.push([a.x0, last], [a.x0 + w * 0.4, mid]);
      }
    });
    return out;
  }
  function at(keys, x) {
    let i = 1;
    while (i < keys.length && keys[i][0] < x) i++;
    const a = keys[i - 1], b = keys[i];
    return !b || b[0] <= a[0] ? (b || a)[1] : a[1] + (b[1] - a[1]) * ease(clamp((x - a[0]) / (b[0] - a[0]), 0, 1));
  }

  function paint(ctx, model, L, W, H, dark, mini, trail) {
    const tint = dark ? LIGHT : INK, step = mini ? 4 : 3;
    const count = Math.max(mini ? 4 : 7, Math.round((mini ? 16 : 45) / L.n));
    const swell = clamp(L.room / L.n * 0.3, 2, mini ? 4 : 24);
    const done = !model.live && !model.gate;
    const stop = done ? W : model.live ? Math.min(W, L.end) : L.end + (mini ? 6 : 26);
    ctx.globalCompositeOperation = dark ? "lighter" : "multiply";
    ctx.lineJoin = "round";
    for (const m of model.members) {
      const [r, g, b] = tint[m.slot % tint.length], keys = trail.get(m.id);
      const own = L.acts.flatMap((a) => a.items.filter((i) => i.member === m.id).map((i) => ({ ...i, kind: a.kind })));
      const silent = m.absent ? (own.filter((i) => i.ok !== false).at(-1)?.x1 ?? L.acts[0]?.x0 ?? 0) + 30 : Infinity;
      const loud = (x) => own.reduce((s, i) => {
        const u = (x - i.x0) / (i.x1 - i.x0);
        return u <= 0 || u >= 1 ? s : Math.max(s, Math.pow(Math.sin(Math.PI * u), 0.55) * (i.ok === false ? 0.25 : 1));
      }, 0);
      const fade = ctx.createLinearGradient(0, 0, W, 0);
      for (let s = 0; s <= 90; s++) {
        const x = s / 90 * W;
        let a = (mini ? 0.3 : 0.2) + loud(x) * (mini ? 0.5 : 0.42);
        if (x > silent) a *= Math.max(0, 1 - (x - silent) / 50);
        if (done && x > L.end) a *= Math.max(0, 1 - (x - L.end) / Math.max(1, W - L.end) * 0.5);
        fade.addColorStop(s / 90, `rgba(${r},${g},${b},${a.toFixed(3)})`);
      }
      ctx.strokeStyle = fade;
      ctx.lineWidth = mini ? 1 : 1.15;
      for (let k = 0; k < count; k++) {
        const o = count > 1 ? k / (count - 1) * 2 - 1 : 0;
        ctx.beginPath();
        for (let x = 0; x <= stop + step; x += step) {
          const px = Math.min(x, stop);
          let y = at(keys, px);
          for (const i of own) {
            if (i.kind !== "critique" || !i.targets?.length || px <= i.x0 || px >= i.x1) continue;
            const to = L.lane.get(i.targets[k % (i.targets.length + 1)]);
            if (to !== undefined) y += (to - y) * Math.pow(Math.sin(Math.PI * (px - i.x0) / (i.x1 - i.x0)), 1.5);
          }
          const width = (mini ? 0.7 : 2.4) + swell * loud(px);
          const drift = Math.sin(px * 0.011 * (1 + (k % 3) * 0.4) + k * 1.9 + m.slot * 2.1);
          y += (o * 0.72 + drift * 0.34) * width;
          px ? ctx.lineTo(px, y) : ctx.moveTo(px, y);
        }
        ctx.stroke();
      }
    }
    ctx.globalCompositeOperation = "source-over";
  }

  function mount(host, options = {}) {
    const mini = !!options.mini;
    host.replaceChildren();
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    const layer = document.createElement("div");
    layer.className = "beamLayer";
    host.append(canvas, layer);
    const ctx = canvas.getContext("2d"), cache = document.createElement("canvas"), haze = document.createElement("canvas");
    let model = null, L = null, W = 0, H = 0, dpr = 1, frame = 0, start = 0, head = null, signature = "";
    let disposed = false, trail = null, active = [];
    const dark = () => document.documentElement.dataset.theme !== "light";

    function render(force = false) {
      if (disposed || !model) return;
      const w = host.clientWidth, h = host.clientHeight;
      if (!w || !h) { signature = ""; return; }
      const pad = mini ? { left: 2, right: 2, top: 3, bottom: 3 } : options.pad(w,h,model);
      // Keep stage labels and hit targets reachable on long timelines. The mini map always fits.
      const width = mini ? w : Math.max(w, Math.min(6000, pad.left + pad.right + model.acts.length * 76));
      const next = JSON.stringify([w, h, dark(), devicePixelRatio, model]);
      if (!force && next === signature) return;
      signature = next; W = width; H = h; dpr = Math.min(2, devicePixelRatio || 1);
      canvas.style.width = layer.style.width = W + "px";
      L = arrange(model, W, H, pad);
      for (const c of [canvas, cache]) { c.width = W * dpr; c.height = H * dpr; }
      const c = cache.getContext("2d");
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      trail = paths(model, L);
      active = L.acts.flatMap(a => a.items.filter(i => i.live));
      paint(c, model, L, W, H, dark(), mini, trail);
      if (!mini) {
        haze.width = W / 2; haze.height = H / 2;
        const z = haze.getContext("2d");
        z.filter = "blur(7px)";
        z.drawImage(cache, 0, 0, W / 2, H / 2);
      }
      options.overlay?.(layer, L, w, H, model);
      cancelAnimationFrame(frame); frame = 0;
      loop(performance.now());
    }
    function loop(now) {
      frame = 0;
      if (disposed || !host.isConnected || !L) return;
      start ||= now;
      const quick = mini || still.matches;
      const grow = quick ? 1 : clamp((now - start) / 1300, 0, 1);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      ctx.save();
      if (grow < 1) { ctx.beginPath(); ctx.rect(0, 0, W * (1 - Math.pow(1 - grow, 3)), H); ctx.clip(); }
      if (!mini) { ctx.globalAlpha = dark() ? 0.95 : 0.4; ctx.drawImage(haze, 0, 0, W, H); ctx.globalAlpha = 1; }
      ctx.drawImage(cache, 0, 0, W, H);
      ctx.restore();
      const fg = dark() ? "255,255,255" : "18,20,28";
      if (model.live && !still.matches) {
        for (const i of active) {
          for (let k = 0; k < 3; k++) {
            const u = ((now / 2600 + k / 3) % 1), x = i.x0 + (i.x1 - i.x0) * u;
            ctx.fillStyle = `rgba(${fg},${(Math.sin(Math.PI * u) * 0.95).toFixed(2)})`;
            ctx.beginPath(); ctx.arc(x, at(trail.get(i.member), x), mini ? 1.3 : 2.4, 0, 7); ctx.fill();
          }
        }
      }
      if (mini && head !== null) { ctx.fillStyle = `rgb(${fg})`; ctx.fillRect(Math.round(head) - 1, 0, 2, H); }
      if (!document.hidden && host.clientWidth && (grow < 1 || model.live && active.length && !still.matches)) frame = requestAnimationFrame(loop);
    }
    const watch = new ResizeObserver(() => render());
    watch.observe(host);
    function resume() {
      cancelAnimationFrame(frame); frame = 0;
      if (!disposed && !document.hidden && host.clientWidth && L) loop(performance.now());
    }
    document.addEventListener("visibilitychange", resume);
    still.addEventListener("change", resume);
    return {
      host,
      destroy() {
        disposed = true;
        cancelAnimationFrame(frame);
        watch.disconnect();
        document.removeEventListener("visibilitychange", resume);
        still.removeEventListener("change", resume);
        model = L = trail = null; active = [];
        for (const c of [canvas, cache, haze]) c.width = c.height = 0;
      },
      set(next) { model = next; render(); },
      repaint() { render(true); },
      // 播放头跟着正在读的那条发言走。
      play(key) {
        const i = L?.acts.flatMap((a) => a.items).find((x) => x.key === key);
        const x = i ? (i.x0 + i.x1) / 2 : null;
        if (x === head) return;
        head = x;
        if (L && !frame) loop(performance.now());
      },
      // 小条上点哪里，就回到那一刻的发言。
      near(x) {
        const all = L?.acts.flatMap((a) => a.items.filter(i => !i.live)) || [];
        return all.sort((a, b) => Math.abs((a.x0 + a.x1) / 2 - x) - Math.abs((b.x0 + b.x1) / 2 - x))[0]?.key;
      },
      get model() { return model; }
    };
  }

  // 还没开始的讨论：按阵容和流程画出预计的样子。
  function sketch(members, { critique = true, peers = null, chair = "", work = false } = {}) {
    const ids = members.map((m) => m.id), n = ids.length, acts = [];
    if (!n) return { members, acts, ghost: true };
    const lead = ids.includes(chair) ? chair : ids[0];
    const span = (i, base) => base + ((i * 37) % 5) * base * 0.13;
    let t = 0;
    const act = (id, kind, items) => { acts.push({ id, kind, items }); t = Math.max(...items.map((i) => i.t1)) + 5; };
    act("propose", "propose", ids.map((id, i) => ({ key: "p" + i, member: id, phase: "propose", t0: t, t1: t + span(i, 150) })));
    if (critique) act("critique", "critique", ids.map((id, i) => {
      const others = [...ids.slice(i + 1), ...ids.slice(0, i)];
      const limit = peers === "all" ? n : peers || (n > 4 ? 2 : n);
      return { key: "c" + i, member: id, phase: "critique", t0: t, t1: t + span(i + 2, 170), targets: others.slice(0, limit) };
    }));
    const s = { key: "s", member: lead, phase: "synthesize", t0: t, t1: t + 170 };
    act("synth-0", "synth", [s, ...ids.filter((id) => id !== lead).map((id, i) =>
      ({ key: "v" + i, member: id, phase: "vote", vote: "agree", t0: s.t1, t1: s.t1 + span(i, 70) }))]);
    if (work) act("task", "task", [{ key: "e", member: ids.find((id) => id !== lead) || lead, phase: "execute", t0: t, t1: t + 120 },
      { key: "r", member: lead, phase: "review", t0: t + 120, t1: t + 220 }]);
    act("finalize", "finalize", [{ key: "f", member: lead, phase: "finalize", t0: t, t1: t + 140 }]);
    return { members, acts, ghost: true };
  }
  return { mount, sketch };
})();
