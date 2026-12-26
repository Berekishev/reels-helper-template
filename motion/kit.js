// Motion toolkit for the reels. Everything is a pure function of time, so any
// frame can be drawn on its own: seek(t) and take a picture.
const stage = document.getElementById('stage');
const INK = '#1b1916', PAPER = '#fbf6ea';
const STONES = ['#8d8a84', '#6f6c67', '#b0573c', '#d9bd8b', '#a5a19a'];
const scenes = [];
window.sfx = [];

const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mix = (a, b, p) => a + (b - a) * p;
const ease = {
  linear: p => p,
  out: p => 1 - Math.pow(1 - p, 4),
  in: p => p * p * p,
  inOut: p => p < 0.5 ? 8 * p ** 4 : 1 - Math.pow(-2 * p + 2, 4) / 2,
  back: p => 1 + 2.4 * Math.pow(p - 1, 3) + 1.4 * Math.pow(p - 1, 2),
  // Falls, lands hard at 45%, rebounds twice. For heavy things such as stones.
  drop: p => p < 0.45 ? (p / 0.45) ** 2
    : p < 0.78 ? 1 - 0.09 * Math.sin(Math.PI * (p - 0.45) / 0.33)
    : 1 - 0.025 * Math.sin(Math.PI * (p - 0.78) / 0.22),
};
const prog = (t, delay, length, curve = ease.out) => curve(clamp((t - delay) / length));
const seeded = n => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
const sound = (t, kind, gain = 1) => window.sfx.push({ t, kind, gain });

function el(parent, css = {}, html = '') {
  const node = document.createElement('div');
  node.className = 'a';
  Object.assign(node.style, css);
  node.innerHTML = html;
  parent.appendChild(node);
  return node;
}
const safe = s => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

// Text box that shrinks its type until it fits the given width and height.
function text(parent, value, { x = 90, y = 0, w = 900, h = 400, size = 80, min = 30, font = 'Onest',
  weight = 800, color = PAPER, align = 'left', line = 1.08 } = {}) {
  const node = el(parent, { left: x + 'px', top: y + 'px', width: w + 'px', fontFamily: font,
    fontWeight: weight, color, textAlign: align, lineHeight: line, fontSize: size + 'px' }, safe(value));
  while (size > min && (node.scrollHeight > h || node.scrollWidth > w)) node.style.fontSize = (size -= 2) + 'px';
  return node;
}

// build(root) lays the scene out once and returns update(t, left): seconds since
// the scene began and seconds until it ends.
function scene(from, to, build, level = 1) {
  const root = el(stage, { inset: '0', zIndex: level });
  const update = build(root);
  scenes.push({ from, to, root, update });
}

window.seek = t => {
  for (const s of scenes) {
    const on = t >= s.from && t < s.to;
    s.root.style.visibility = on ? 'visible' : 'hidden';
    if (on) s.update(t - s.from, s.to - t);
  }
};

const place = (node, x, y, scale = 1, turn = 0, opacity = 1) => {
  node.style.transform = `translate(${x}px,${y}px) rotate(${turn}deg) scale(${scale})`;
  node.style.opacity = opacity;
};
const shade = (hex, k) => '#' + [1, 3, 5].map(i =>
  Math.round(clamp(parseInt(hex.slice(i, i + 2), 16) * k, 0, 255)).toString(16).padStart(2, '0')).join('');

// A paving stone: solid block with a visible side and a contact shadow.
function stone(parent, { x, y, w, h, color, depth = 14, radius = 12 }) {
  return el(parent, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px', background: color,
    borderRadius: radius + 'px',
    boxShadow: `inset 0 3px 0 ${shade(color, 1.18)}, 0 ${depth}px 0 ${shade(color, 0.62)}, 0 ${depth + 16}px 26px rgba(0,0,0,.42)` });
}

// ---------- ready-made scenes ----------

// Soft darkening that keeps type readable without a box. edge: 'top', 'bottom' or 'full'.
function scrim(root, edge = 'bottom', strength = 0.72) {
  const c = a => `rgba(14,13,11,${(a * strength).toFixed(3)})`;
  return el(root, { inset: '0', background: edge === 'full' ? c(1)
    : `linear-gradient(${edge === 'top' ? 180 : 0}deg, ${c(1)} 0%, ${c(0.82)} 26%, ${c(0.32)} 48%, ${c(0)} 66%)` });
}

// Type that rises out of an invisible edge, one line after another. Returns show(t, left).
function reveal(parent, value, { delay = 0, step = 0.09, length = 0.75, ...style } = {}) {
  const probe = text(parent, value, style), size = parseFloat(probe.style.fontSize);
  const words = String(value).split(/\s+/).filter(Boolean), rows = [];
  probe.textContent = 'Ә'; const high = probe.offsetHeight;
  for (const word of words) {
    const tried = [...(rows.at(-1) || []), word];
    probe.textContent = tried.join(' ');
    if (rows.length && probe.offsetHeight <= high * 1.2) rows[rows.length - 1] = tried; else rows.push([word]);
  }
  probe.remove();
  const { x = 90, y = 0, w = 900 } = style;
  const lines = rows.map((row, i) => {
    // The mask is taller than the line, so that letters such as Қ and Й keep their marks.
    const mask = el(parent, { left: x + 'px', top: y + i * high - size * 0.16 + 'px', width: w + 'px', height: high + size * 0.32 + 'px', overflow: 'hidden' });
    return el(mask, { left: '0', top: size * 0.16 + 'px', width: '100%', whiteSpace: 'nowrap', fontFamily: style.font || 'Onest', fontWeight: style.weight || 800,
      fontSize: size + 'px', lineHeight: style.line || 1.08, color: style.color || PAPER, textAlign: style.align || 'left' }, safe(row.join(' ')));
  });
  const show = (t, left = 9) => lines.forEach((line, i) => {
    const p = prog(t, delay + i * step, length), out = ease.in(1 - clamp((left - (lines.length - 1 - i) * 0.03) / 0.35));
    line.style.transform = `translateY(${(1 - p) * 135 - out * 40}%)`;
    line.style.opacity = 1 - out;
  });
  show.height = rows.length * high;
  return show;
}

const fade = (t, left, into = 0.5, away = 0.4) => prog(t, 0, into) * clamp(left / away);

// Opening title: large quiet type over the picture and one thin line.
function hook(from, to, title, accent) {
  scene(from, to, root => {
    const dark = scrim(root, 'bottom', 0.8);
    const bar = el(root, { left: '90px', top: '880px', width: '96px', height: '5px', background: accent, transformOrigin: '0 50%' });
    const show = reveal(root, title, { x: 90, y: 925, w: 900, h: 370, size: 104, min: 56, font: 'Geologica', weight: 600, line: 1.1, delay: 0.1 });
    return (t, left) => {
      dark.style.opacity = clamp(left / 0.4);  // the first frame is already readable as a cover
      bar.style.transform = `scaleX(${prog(t, 0, 0.6) * clamp(left / 0.3)})`;
      show(t + 0.5, left);
    };
  });
}

// A few spoken words that matter, low in the frame.
function phrase(from, to, value, accent) {
  scene(from, to, root => {
    const dark = scrim(root, 'bottom', 0.6);
    const bar = el(root, { left: '90px', top: '1090px', width: '5px', height: '150px', background: accent, transformOrigin: '50% 0' });
    const show = reveal(root, value, { x: 128, y: 1090, w: 850, h: 170, size: 72, min: 44, font: 'Geologica', weight: 500, line: 1.12 });
    bar.style.height = show.height + 'px';
    return (t, left) => {
      dark.style.opacity = fade(t, left);
      bar.style.transform = `scaleY(${prog(t, 0, 0.6) * clamp(left / 0.3)})`;
      show(t, left);
    };
  });
}

// One dark frame-wide breath over a cut. Most cuts are better left clean.
function dip(at) {
  scene(at - 0.22, at + 0.3, root => {
    const veil = el(root, { inset: '0', background: '#0e0d0b' });
    return t => { veil.style.opacity = t < 0.22 ? ease.in(t / 0.22) : 1 - prog(t, 0.22, 0.3, ease.inOut); };
  }, 9);
}

// One big figure over the picture. value: "10 000 ₸", "5 жыл", "6-12 ай".
function number(from, to, { title = '', value, note = '' }, accent) {
  scene(from, to, root => {
    const dark = scrim(root, 'bottom', 0.85);
    const head = reveal(root, title, { x: 90, y: 800, w: 900, h: 110, size: 46, weight: 500, delay: 0.1 });
    const figure = text(root, value, { x: 84, y: 890, w: 912, h: 230, size: 200, min: 90, font: 'Geologica', weight: 500, color: accent, line: 1.1 });
    figure.style.whiteSpace = 'nowrap';
    const bar = el(root, { left: '90px', top: 890 + figure.offsetHeight + 14 + 'px', width: '900px', height: '3px', background: 'rgba(251,246,234,.45)', transformOrigin: '0 50%' });
    const foot = reveal(root, note, { x: 90, y: 890 + figure.offsetHeight + 46, w: 900, h: 110, size: 44, weight: 500, delay: 0.45 });
    return (t, left) => {
      dark.style.opacity = fade(t, left);
      head(t, left); foot(t, left);
      place(figure, 0, mix(46, 0, prog(t, 0.15, 0.9)), 1, 0, prog(t, 0.15, 0.6) * clamp(left / 0.35));
      bar.style.transform = `scaleX(${prog(t, 0.3, 0.9, ease.inOut)})`; bar.style.opacity = clamp(left / 0.35);
    };
  });
}

// Two to four short points, one under another, with hairlines between them.
function list(from, to, { title = '', items, marks }, accent) {
  marks = marks || items.map((_, i) => from + 0.35 + i * 0.5);
  scene(from, to, root => {
    const dark = scrim(root, 'bottom', 0.88), top = 1240 - items.length * 116;
    const head = reveal(root, title, { x: 90, y: top - 96, w: 900, h: 80, size: 44, weight: 500, color: accent });
    const rows = items.map((item, i) => {
      const y = top + i * 116, wait = marks[i] - from;
      const hair = el(root, { left: '90px', top: y + 'px', width: '900px', height: '2px', background: 'rgba(251,246,234,.35)', transformOrigin: '0 50%' });
      return { hair, wait, show: reveal(root, item, { x: 90, y: y + 24, w: 900, h: 74, size: 58, min: 34, font: 'Geologica', weight: 500, delay: wait }) };
    });
    return (t, left) => {
      dark.style.opacity = fade(t, left); head(t, left);
      rows.forEach(({ hair, wait, show }) => {
        hair.style.transform = `scaleX(${prog(t, wait - 0.1, 0.8, ease.inOut)})`; hair.style.opacity = clamp(left / 0.35);
        show(t, left);
      });
    };
  });
}

// Cut through a paved surface. items are the layers from top to bottom, up to four.
function layers(from, to, { title = '', items, marks }, accent) {
  const n = items.length;
  // Ground goes in first, paving last, unless the voice sets the order.
  marks = marks || items.map((_, i) => from + 0.4 + (n - 1 - i) * 0.5);
  const looks = [accent, '#d9bd8b', '#8d8a84', '#7a5237'];
  scene(from, to, root => {
    const dark = scrim(root, 'full', 0.78), box = el(root, { left: '70px', top: '330px', width: '940px', height: '900px' });
    const head = text(box, title, { x: 56, y: 46, w: 828, h: 120, size: 54, font: 'Geologica', weight: 500, color: PAPER });
    const W = 250, D = 112, H = 96, cx = 330, top = 322, gap = 116;
    const slabs = items.map((item, i) => {
      const c = looks[Math.min(i, 3)], y = top + i * gap, grain = [];
      for (let k = 0; k < 46 && i; k++) {
        const u = seeded(k + i * 90), v = seeded(k * 3 + i * 40), r = i === 2 ? 5 + 8 * seeded(k + 7) : 2.5, right = k % 2;
        const px = right ? cx + u * W : cx - W + u * W, edge = right ? y + D - u * D : y + u * D;
        grain.push(`<circle cx="${px}" cy="${edge + 12 + v * (H - 24)}" r="${r}" fill="${shade(c, right ? 0.95 : 0.55)}"/>`);
      }
      let joints = '';
      if (!i) for (let k = 1; k < 5; k++) {
        const f = k / 5;
        joints += `<path d="M${cx - W * (1 - f)} ${y - D * f + 0} l${W} ${D} v${H}" /><path d="M${cx + W * (1 - f)} ${y - D * f} l${-W} ${D} v${H}" />`;
      }
      const svg = el(box, { inset: '0', zIndex: 10 - i }, `<svg width="940" height="900">
        <path d="M${cx - W} ${y} L${cx} ${y - D} L${cx + W} ${y} L${cx} ${y + D}Z" fill="${shade(c, 1.12)}"/>
        <path d="M${cx - W} ${y} L${cx} ${y + D} V${y + D + H} L${cx - W} ${y + H}Z" fill="${shade(c, 0.72)}"/>
        <path d="M${cx + W} ${y} L${cx} ${y + D} V${y + D + H} L${cx + W} ${y + H}Z" fill="${c}"/>
        ${grain.join('')}<g fill="none" stroke="${shade(c, 0.5)}" stroke-width="5">${joints}</g></svg>`);
      const label = text(box, item, { x: 640, y: 0, w: 270, h: 96, size: 42, min: 26, weight: 500, color: i ? PAPER : accent });
      label.style.top = y + H / 2 + 26 - label.offsetHeight / 2 + 'px';
      return { svg, label };
    });
    return (t, left) => {
      dark.style.opacity = fade(t, left); box.style.opacity = clamp(left / 0.35);
      place(head, mix(-50, 0, prog(t, 0.15, 0.4)), 0);
      slabs.forEach(({ svg, label }, i) => {
        const wait = marks[i] - from, p = clamp((t - wait) / 0.8);
        place(svg, 0, mix(-90, 0, ease.out(p)), 1, 0, clamp(p * 2.5));
        place(label, mix(60, 0, prog(t, wait + 0.2, 0.35)), 0, 1, 0, prog(t, wait + 0.2, 0.25));
      });
    };
  });
}

// Running subtitles, for a reference that has them. Other reels go without.
function subtitles(groups, accent, y = 1330) {
  for (const g of groups) scene(g.start, g.end, root => {
    const line = el(root, { left: '60px', width: '960px', top: y + 'px', textAlign: 'center', whiteSpace: 'nowrap',
      fontWeight: 600, fontSize: '56px', lineHeight: 1.25, color: PAPER,
      textShadow: '0 2px 18px rgba(0,0,0,.7)' });
    const spans = g.words.map(w => {
      const s = document.createElement('span');
      Object.assign(s.style, { position: 'relative', display: 'inline-block', margin: '0 8px', zIndex: 1 });
      s.textContent = w.text; line.appendChild(s); return s;
    });
    let size = 56;
    while (line.scrollWidth > 960 && size > 40) line.style.fontSize = (size -= 3) + 'px';
    return t => {
      const now = t + g.start;
      let i = 0;
      g.words.forEach((w, k) => { if (now >= w.start - 0.02) i = k; });
      spans.forEach((s, k) => { s.style.color = k === i ? accent : PAPER; });
      line.style.opacity = prog(t, 0, 0.15);
    };
  }, 6);
}

// Closing invitation: the picture goes quiet and the address stays.
function cta(from, to, { title, button, badges = [], contacts = '' }, accent, name = '') {
  scene(from, to, root => {
    const veil = scrim(root, 'full', 0.8);
    const mark = text(root, name, { x: 90, y: 420, w: 900, h: 70, size: 44, font: 'Geologica', weight: 500, color: accent, align: 'center' });
    const bar = el(root, { left: '492px', top: '510px', width: '96px', height: '3px', background: accent });
    const head = reveal(root, title, { x: 90, y: 560, w: 900, h: 260, size: 100, min: 56, font: 'Geologica', weight: 600, align: 'center', line: 1.12, delay: 0.15 });
    const below = 560 + head.height + 44;
    const call = text(root, button, { x: 90, y: below, w: 900, h: 80, size: 50, weight: 500, align: 'center' });
    const phone = contacts ? text(root, contacts, { x: 90, y: below + 110, w: 900, h: 190, size: 46, weight: 600, align: 'center', line: 1.5 }) : null;
    if (phone) phone.style.whiteSpace = 'pre-line';
    const foot = text(root, badges.join('   ·   '), { x: 60, y: 1215, w: 960, h: 60, size: 34, min: 24, weight: 500, align: 'center', color: 'rgba(251,246,234,.72)' });
    return t => {
      veil.style.opacity = prog(t, 0, 0.6, ease.inOut);
      place(mark, 0, 0, 1, 0, prog(t, 0.1, 0.6));
      bar.style.transform = `scaleX(${prog(t, 0.2, 0.7, ease.inOut)})`;
      head(t);
      place(call, 0, mix(24, 0, prog(t, 0.45, 0.7)), 1, 0, prog(t, 0.45, 0.6));
      if (phone) place(phone, 0, mix(24, 0, prog(t, 0.6, 0.7)), 1, 0, prog(t, 0.6, 0.6));
      place(foot, 0, 0, 1, 0, prog(t, 0.85, 0.7));
    };
  });
}

// Small company name that stays on screen until the invitation.
function brand(from, to, name, accent) {
  scene(from, to, root => {
    const mark = text(root, name, { x: 90, y: 236, w: 900, h: 50, size: 34, font: 'Geologica', weight: 500, align: 'center' });
    mark.style.textShadow = '0 1px 14px rgba(0,0,0,.6)';
    return (t, left) => { mark.style.opacity = 0.92 * prog(t, 0, 0.6) * clamp(left / 0.4); };
  });
}
