// The page as static files for the chat server (docs/spec.md 8).
import { readdirSync, readFileSync } from "node:fs";
import { defineConfig } from "vite";

const packages = new URL("./node_modules/", import.meta.url);
const read = (path) => readFileSync(new URL(path, packages));

// Everything that ends up in the built files, with what these packages need themselves.
const SHIPPED = [
  "d3-color", "d3-dispatch", "d3-drag", "d3-ease", "d3-force", "d3-interpolate", "d3-quadtree", "d3-selection",
  "d3-timer", "d3-transition", "d3-zoom", "dompurify", "entities", "katex", "linkify-it", "markdown-it", "mdurl", "pdfjs-dist",
  "punycode.js", "react", "react-dom", "scheduler", "uc.micro",
];

/** Files that no import names: the image decoders of PDF.js, and the licences. */
const extras = {
  name: "extras",
  generateBundle() {
    const add = (fileName, source) => this.emitFile({ type: "asset", fileName, source });
    for (const name of ["jbig2", "openjpeg"])
      add(`wasm/${name}_nowasm_fallback.js`, read(`pdfjs-dist/wasm/${name}_nowasm_fallback.js`));
    for (const name of SHIPPED) {
      const file = readdirSync(new URL(`${name}/`, packages)).find((f) => /^licen[cs]e/i.test(f));
      if (!file) this.error(`${name} has no licence file`);
      add(`licenses/${name}.txt`, read(`${name}/${file}`));
    }
    for (const name of ["JBIG2", "OPENJPEG", "PDFJS_JBIG2", "PDFJS_OPENJPEG"])
      add(`licenses/pdfjs-dist-${name.toLowerCase().replace("_", "-")}.txt`, read(`pdfjs-dist/wasm/LICENSE_${name}`));
  },
};

/** Every browser that can show the page reads woff2; leave out KaTeX's older fonts. */
const fonts = {
  name: "fonts",
  enforce: "pre",
  transform(code, id) {
    if (!id.includes("katex") || !id.endsWith(".css")) return null;
    return code.replace(/,\s*url\([^)]*\.(?:woff|ttf)\)\s*format\([^)]*\)/g, "");
  },
};

export default defineConfig({
  base: "/static/",
  plugins: [extras, fonts],
  build: {
    outDir: "../src/pg_retrieve_chat/static",
    emptyOutDir: true,
    assetsInlineLimit: 0, // the content security policy allows nothing inline
  },
});
