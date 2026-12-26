// Used when Claude's own design for a reel cannot be drawn.
const A = reel.accent;
brand(0, reel.cta.from, reel.brand, A);
hook(0, reel.hook.to, reel.hook.title, A);
reel.phrases.forEach(p => act(p.from, p.to, p.text, p.act, A));
reel.cards.forEach(c => ({ number, list, layers })[c.kind](c.from, c.to, c, A));
cta(reel.cta.from, reel.total, reel.cta, A, reel.brand);
