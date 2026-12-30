// The GitHub box of Home's add form: what it reads, when it shows, what it sends, and the
// words for each outcome of `POST /api/github-create`.
//
// The box shows only while `/api/github-account` has given an account and there is a Git
// repo to connect: a new folder of a kind that gets one, or a folder that exists and has
// one. Off unless ticked; ticked, Private is picked, and Public is one click. With Public, a
// second tick, on at first, switches on the check for a public repo, and it shows only
// while an installed package offers that check. While the box is ticked, the name is read
// with `/api/github-name`; one the account has already holds the add.
//
// The repo is asked for after the add is made, as a second request. Every outcome has its
// lines, and every one but a repo made with nothing to read counts as a notice.

import type { Acted } from "./views.ts";

/** The account, and whether an installed package offers the check for a public repo. */
export interface GithubAccount {
  account: string | null;
  publicCheck: boolean;
}

/** `/api/github-account`'s value, or null when it isn't one. */
export function parseGithubAccount(data: unknown): GithubAccount | null {
  if (typeof data !== "object" || data === null) return null;
  const { account, public_check: publicCheck } = data as Record<string, unknown>;
  if ((account !== null && typeof account !== "string") || typeof publicCheck !== "boolean") return null;
  return { account: account === "" ? null : account, publicCheck };
}

/** Whether the account has a repo of a name: `yes`, `no` or `unknown`. */
export type NameState = "yes" | "no" | "unknown";

/** `/api/github-name`'s value for `name`, or null when it isn't one or is for another name. */
export function parseGithubName(data: unknown, name: string): NameState | null {
  if (typeof data !== "object" || data === null) return null;
  const { name: named, state } = data as Record<string, unknown>;
  if (named !== name || (state !== "yes" && state !== "no" && state !== "unknown")) return null;
  return state;
}

/** The route that reads whether the account has a repo named `name`. */
export function githubNameRoute(name: string): string {
  return `api/github-name?${new URLSearchParams({ name }).toString()}`;
}

/** What the box holds: ticked or not, the visibility, and the public check's tick. */
export interface GithubPick {
  ticked: boolean;
  visibility: "private" | "public";
  check: boolean;
}

/** The box as it starts: unticked, with Private picked and the check on. */
export function emptyPick(): GithubPick {
  return { ticked: false, visibility: "private", check: true };
}

/** Whether the box shows: an account is known, and there is a Git repo to connect, a new
 * folder whose kind gets one (`mint` `git`), or a folder that exists and has one. */
export function boxShown(account: GithubAccount | null, { create, mint, hasGit }:
    { create: boolean; mint: string | null; hasGit: boolean | null }): boolean {
  if (account === null || account.account === null) return false;
  return create ? mint === "git" : hasGit === true;
}

export const BOX_SAYS = "Also make a GitHub repo for it";
export const NOTHING_UPLOADED = "Nothing is uploaded until you push.";
export const CHECK_SAYS = "Check everything for keys and private names before it goes public";
export const CHECK_MORE = "Reads each push before it leaves, old commits too. It also refuses force pushes, "
  + "version tags until you allow them, and old commits that carry an agent's trace, such as a session link.";

/** The line under the two choices: the repo it makes. */
export function repoLine(account: string, name: string): string {
  return `Makes ${account}/${name} on GitHub and connects the folder.`;
}

/** Whether the check's line shows: Public picked, and a package offers the check. */
export function checkShown(account: GithubAccount | null, pick: GithubPick): boolean {
  return pick.ticked && pick.visibility === "public" && account?.publicCheck === true;
}

/** The line for a name the account has already, else null. */
export function takenLine(name: string, state: NameState | null): string | null {
  return state === "yes" ? `You already have a GitHub repo named ${name}. Pick another name, or untick this.` : null;
}

/** `POST /api/github-create`'s body for project `key`, or null when the box isn't ticked. */
export function createBody(key: string, pick: GithubPick, account: GithubAccount | null):
    { key: string; visibility: string; public_check?: boolean } | null {
  if (!pick.ticked) return null;
  if (pick.visibility === "private") return { key, visibility: "private" };
  return { key, visibility: "public", public_check: checkShown(account, pick) && pick.check };
}

/** What the window says while GitHub is asked. */
export function askingLine(key: string): string {
  return `Added ${key}. Making its GitHub repo…`;
}

/** The answer of `POST /api/github-create`. */
export interface Created {
  state: string;
  repo: string | null;
  url: string | null;
  line: string;
  command: string | null;
  marked: boolean | null;
  enable: string | null;
  lines: string[];
}

/** `POST /api/github-create`'s value, or null when it isn't one. */
export function parseCreated(data: unknown): Created | null {
  if (typeof data !== "object" || data === null) return null;
  const d = data as Record<string, unknown>;
  const maybe = (value: unknown): value is string | null => value === null || typeof value === "string";
  if (typeof d.state !== "string" || !maybe(d.repo) || !maybe(d.url) || typeof d.line !== "string"
      || !maybe(d.command) || !maybe(d.enable) || (d.marked !== null && typeof d.marked !== "boolean")
      || !Array.isArray(d.lines) || !d.lines.every((line) => typeof line === "string")) return null;
  return { state: d.state, repo: d.repo, url: d.url, line: d.line, command: d.command,
           marked: d.marked as boolean | null, enable: d.enable, lines: d.lines as string[] };
}

/** How the form ends a GitHub request: its tone, its lines, and whether they are notices. */
export interface GithubSaid {
  tone: "ok" | "error" | "warn";
  lines: string[];
  notices: boolean;
}

export const NOT_CONNECTED = "The GitHub repo is there, but the folder isn't connected to it.";
export const CHECK_OFF = "Moxi's check for keys and private names isn't on for it.";
export const CHECK_MAYBE = "Moxi's check for keys and private names may or may not be on for it.";
export const PUBLIC_UNMARKED = "The GitHub repo is there and public, but Moxi's check for keys and private names "
  + "isn't on for it.";

/** The address of `repo` on GitHub. */
export function repoUrl(repo: string): string {
  return `https://github.com/${repo}`;
}

/** The line that names the address to look at. */
function lookAt(url: string): string {
  return `Look at ${url}`;
}

/** The made repo's own line. */
export function madeLine(key: string): string {
  return `Added ${key} and made its GitHub repo.`;
}

/** What the form says of `POST /api/github-create`'s answer for project `key`. `asked`:
 * whether the check for a public repo was asked for; `account`, the account the form
 * read, for an answer that was lost; `root`, the project's folder. */
export function githubSaid(acted: Acted<Created>, key: string, { asked, account, root, separator }:
    { asked: boolean; account: string | null; root: string; separator: string }): GithubSaid {
  if (acted.outcome === "refused") {
    return { tone: "error", lines: [`Added ${key}. Its GitHub repo wasn't made: ${acted.text}`], notices: true };
  }
  if (acted.outcome === "unknown") {
    const lines = [`Added ${key}. GitHub didn't answer in time, so its repo may or may not be there.`];
    if (account !== null) lines.push(lookAt(repoUrl(`${account}/${key}`)));
    if (asked) {
      lines.push(CHECK_MAYBE, `To see whether it is on: git -C ${shellWord(root, separator === "\\")} config --get moxi-publishing.public`);
    }
    return { tone: "warn", lines, notices: true };
  }
  const created = acted.value;
  const enable = created.enable !== null ? [CHECK_OFF, `To switch it on: ${created.enable}`] : [];
  switch (created.state) {
    case "made":
      if (created.marked === false) {
        return { tone: "warn", notices: true,
                 lines: [madeLine(key), PUBLIC_UNMARKED, ...(created.enable !== null ? [`To switch it on: ${created.enable}`] : [])] };
      }
      return { tone: "ok", lines: [madeLine(key), ...created.lines], notices: created.lines.length > 0 };
    case "refused":
      return { tone: "error", notices: true,
               lines: [`Added ${key}. Its GitHub repo wasn't made: ${created.line || "gh refused it."}`,
                       ...(created.command !== null ? [`To try again: ${created.command}`] : [])] };
    case "not_connected":
      return { tone: "warn", notices: true,
               lines: [NOT_CONNECTED, ...(created.command !== null ? [`To connect it: ${created.command}`] : []), ...enable] };
    case "timeout":
      return { tone: "warn", notices: true,
               lines: [`Added ${key}. GitHub didn't answer in time, so its repo may or may not be there.`,
                       ...(created.url !== null ? [lookAt(created.url)] : []), ...enable] };
    case "connected_already":
      return { tone: "warn", notices: true,
               lines: [`This folder is connected to ${created.repo ?? "another address"} already, so no repo was made.`] };
    case "no_repo":
      return { tone: "error", notices: true,
               lines: [`Added ${key}. Its GitHub repo wasn't made: the folder isn't the top of a Git repo of its own.`] };
    case "no_account":
      return { tone: "error", notices: true,
               lines: [`Added ${key}. Its GitHub repo wasn't made: gh isn't signed in to GitHub on this computer.`] };
    default:
      return { tone: "warn", notices: true, lines: [`Added ${key}. Its GitHub repo may or may not be there.`] };
  }
}

/** The characters PowerShell ends a single-quoted string at, each doubled inside one: the
 * plain quote and the four typographic ones, as the core's `pasted_line` doubles them. */
const PS_QUOTES = /['\u2018\u2019\u201a\u201b]/g;

/** `word` as one word this system's shell takes, PowerShell's with `windows`, else a
 * POSIX shell's: bare when it holds only safe characters, else in single quotes. */
export function shellWord(word: string, windows: boolean): string {
  if (/^[A-Za-z0-9_./\\:~+-]+$/.test(word)) return word;
  return windows ? `'${word.replace(PS_QUOTES, (quote) => quote + quote)}'` : `'${word.replace(/'/g, "'\\''")}'`;
}
