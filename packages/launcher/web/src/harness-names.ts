let names: Record<string, string> = {
  claude: "Claude Code", codex: "Codex", grok: "Grok Build", muse: "Muse Code",
};

export function setHarnessNames(value: unknown): void {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return;
  names = Object.fromEntries(Object.entries(value).filter(
    (row): row is [string, string] => typeof row[1] === "string"));
}

export const displayName = (name: string): string => Object.hasOwn(names, name) ? names[name] : name;
