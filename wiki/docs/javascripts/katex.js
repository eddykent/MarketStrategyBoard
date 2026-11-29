// Render $...$ and $$...$$ maths written with pymdownx.arithmatex (generic mode), on every page load.
// Note: in JavaScript "\\(" is the two characters \( . A bare "\(" is just "(", which turned every ordinary
// bracket on every page into maths (fixed 2026-11-29).
document$.subscribe(({ body }) => {
  renderMathInElement(body, {
    delimiters: [
      { left: "$$", right: "$$", display: true },
      { left: "$", right: "$", display: false },
      { left: "\\(", right: "\\)", display: false },
      { left: "\\[", right: "\\]", display: true },
    ],
  });
});
