// What a question that starts with "/" does (docs/spec.md 3). Nothing of it goes to the agent.

export interface Command {
  name: string;
  /** What may follow the name. */
  words?: string;
  about: string;
  run: (words: string) => void;
}

const typed = (text: string) => {
  const [, name = "", words] = /^\/(\S*)(?:\s+(.*))?$/s.exec(text) ?? [];
  return { name: name.toLowerCase(), words: words?.trim() ?? "", named: /^\/\S*\s/.test(text) };
};

export const isCommand = (text: string) => text.startsWith("/");

/** The commands to offer for what has been typed so far. */
export function offered(text: string, commands: Command[]): Command[] {
  if (!isCommand(text)) return [];
  const { name, named } = typed(text);
  return commands.filter((c) => (named ? c.name === name : c.name.startsWith(name)));
}

/** The command that was typed in full, with what follows it. */
export function exact(text: string, commands: Command[]) {
  const { name, words } = typed(text);
  const command = commands.find((c) => c.name === name);
  return command && { command, words };
}
