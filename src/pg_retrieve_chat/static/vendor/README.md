Libraries of the page, unchanged copies from the npm registry, checked against its hashes:

| Library | Version | Licence | Files |
|---|---|---|---|
| markdown-it | 14.3.3 | MIT | `markdown-it.min.js` |
| KaTeX | 0.19.1 | MIT | `katex.mjs`, `katex.min.css`, `fonts/` (woff2 only) |
| DOMPurify | 3.5.1 | MPL-2.0 or Apache-2.0 | `purify.es.mjs` |
| PDF.js (`pdfjs-dist`) | 6.5.438 | Apache-2.0 | `pdf.min.mjs`, `pdf.worker.min.mjs`, `wasm/` (only the decoders in JavaScript) |

The decoders in `wasm/` are PDFium's for CCITT and JBIG2 images (BSD-3-Clause and Apache-2.0) and OpenJPEG for
JPEG 2000 (BSD-2-Clause), compiled by the PDF.js project. Update them together with PDF.js.
