// Render $...$ and $$...$$ maths written with pymdownx.arithmatex (generic mode), on every page load.
document$.subscribe(({ body }) => {
  renderMathInElement(body, {
    delimiters: [
      { left: "$$", right: "$$", display: true },
      { left: "$", right: "$", display: false },
      { left: "\(", right: "\)", display: false },
      { left: "\[", right: "\]", display: true },
    ],
  });
});
