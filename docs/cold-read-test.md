# Cold-read test

Run against the finished story page (`site/index.html`), reading only the rendered
page text, no prior context. If any answer below needed something not actually on
the page, the page would not be done. All four could be answered from the page alone.

## 1. What does Tripwire do?

It deliberately breaks a real AI pipeline on purpose, killing a server, draining its
budget, cutting its network, the same way a fire drill tests a building before a real
fire, then watches exactly what the system does.

## 2. Why would anyone need it?

Because an AI system can fail in a way that looks fine on the surface: a confident,
well-cited answer that is actually wrong. Nothing else catches that unless someone
goes looking for it on purpose, which is what the "spot the wrong answer" section
shows directly.

## 3. What did it actually find?

That the pipeline's own checker approved a wrong medical answer (it mixed up two age
groups from a real guideline), and that fixing this took more than one try: adding a
second checker first introduced new, real mistakes of its own (0.45 verified rate)
before a stronger judge model got it right (0.64), with the honest middle step shown,
not hidden.

## 4. Is it real, and what does it not do?

Yes: three fault types were run against a live system with real recorded timings
(13.97s, 0.16s, 90.0s), replayed on the page, and the wrong-answer example is a real
retrieved question and answer pair, not a mockup. It is not open source, not a medical
product, and was tested on 11 real questions, not thousands, all stated plainly on the
page rather than buried in a footnote.
