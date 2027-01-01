// The part of markdown-it that render.ts uses; the package brings no types.
declare module "markdown-it" {
  export interface Token {
    content: string;
    block: boolean;
    level: number;
    nesting: number;
    map: [number, number] | null;
    attrs: [string, string][] | null;
    attrSet(name: string, value: string): void;
  }
  export interface InlineState {
    src: string;
    pos: number;
    posMax: number;
    push(type: string, tag: string, nesting: number): Token;
  }
  export interface BlockState {
    src: string;
    line: number;
    bMarks: number[];
    eMarks: number[];
    tShift: number[];
    push(type: string, tag: string, nesting: number): Token;
  }
  type Rule = (tokens: Token[], index: number) => string;
  export default class MarkdownIt {
    constructor(options: { html: boolean; linkify: boolean; typographer: boolean });
    inline: { ruler: { before(at: string, name: string, rule: (state: InlineState, silent: boolean) => boolean): void } };
    block: {
      ruler: {
        before(
          at: string,
          name: string,
          rule: (state: BlockState, start: number, end: number, silent: boolean) => boolean,
          options: { alt: string[] },
        ): void;
      };
    };
    core: { ruler: { push(name: string, rule: (state: { tokens: Token[] }) => void): void } };
    renderer: { rules: Record<string, Rule> };
    utils: { escapeHtml(text: string): string };
    render(text: string): string;
    renderInline(text: string): string;
  }
}
