document$.subscribe(({ body }) => {
  renderMathInElement(body, {
    delimiters: [
      { left: "$$",  right: "$$",  display: true },
      { left: "$",   right: "$",   display: false },
      { left: "\\(", right: "\\)", display: false },
      { left: "\\[", right: "\\]", display: true },
      // marimo's own delimiters: an mo.md() inside a layout helper such as
      // mo.hstack is exported as HTML, with its maths in <marimo-tex> tags.
      // https://jmarshrossney.github.io/marimo-md-export/troubleshooting.html#math-is-broken-for-momd-inside-a-layout-helper
      { left: "||(", right: "||)", display: false },
      { left: "||[", right: "||]", display: true }
    ],
  })
})
