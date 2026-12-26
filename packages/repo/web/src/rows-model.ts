// The `Repos` table from `/api/repos`: one `<moxi-ui-row layout="table">` per repo, with
// the words of its cells, its problem line and its acts, the projects with no hooks after
// them, and the page header's summary. No DOM, so the Node tests read it.

import type { Times } from "/m/ui/client.js";

import type { PieceRow, RepoRow, Repos, SpecRow, Unindexed } from "./feed.ts";
import { historyLatest } from "./history-model.ts";
import { type Item, itemOrder, leadOrder, repoItems, stopsEvery, type Verdict, type Weight } from "./items-model.ts";
import {
  byGitOrder, canRefuse, counted, eventWords, pieceName, recordSeconds, refuseWord, repoName, whenWord,
} from "./words.ts";

/** A plain mark's state, as `<moxi-ui-mark plain>` draws it. */
export type Mark = "done" | "failed" | "off" | "yours";

/** A row's State cell: its mark and its words, which are heavy for a need. */
export interface StateView {
  mark: Mark;
  words: string;
  need: boolean;
}

/** One repo's row. */
export interface RowView {
  /** The repo's root: one key per row. */
  key: string;
  /** The repo, or null for a project's repo with no hooks drawn as a row. */
  repo: RepoRow | null;
  /** The project with no hooks the row stands for, when it stands for one. */
  unindexed: Unindexed | null;
  name: string;
  /** The Pieces cell: the pieces in run order. */
  where: string;
  /** The short words of the row's state, or null; heavy for a need. */
  fact: string | null;
  factHeavy: boolean;
  /** The State cell. */
  state: StateView;
  /** The Latest cell: the news of no need, joined ` · `, or null. */
  latest: string | null;
  /** The latest includes news from today's hook history. */
  hasHistoryNews: boolean;
  /** The problem line under the row: the news of a need, joined ` · `, or null. */
  note: string | null;
  /** The row has `Open`. */
  open: boolean;
  /** The row has `Refresh`: one of its items' fixes is a refresh. */
  refresh: boolean;
  /** The row has `Add`: a repo not in repo's list, which `Add` puts in it. */
  add: boolean;
  /** The row has `Add` that opens the repo with `Add a piece` open: a repo in the list
   * with no piece, where adding the repo itself would write nothing. */
  addPiece: boolean;
  /** The repo's folder is gone. */
  gone: boolean;
  /** Its items, in `Hooks`' order. */
  items: Item[];
}

/** The `No hooks` group after the rows: a row per project with no hooks, each with its
 * `Add`. */
export interface NoHooks {
  /** The group's heading row: `No hooks`. */
  label: string;
  rows: RowView[];
}

export interface ReposView {
  rows: RowView[];
  /** Null without projects, with none to name, or when each is a row of its own. */
  noHooks: NoHooks | null;
}

/** The heading of the group of projects with no hooks. */
export const NO_HOOKS = "No hooks";
/** Past this many projects with no hooks, the rest fold behind `Show`. */
export const NO_HOOKS_PAST = 5;

/** One column of the `Repos` table: its label, and when it goes in a box narrower than
 * 960 px (1 first, then 2; null never). The chevron's column is the row's own. */
export interface Column {
  key: "repo" | "pieces" | "state" | "latest" | "act";
  label: string;
  drops: number | null;
}

/** The `Repos` table's columns, in order: the repo's name, its pieces, its state, its news,
 * and the closed row's one act. */
export const COLUMNS: readonly Column[] = [
  { key: "repo", label: "Repo", drops: null },
  { key: "pieces", label: "Pieces", drops: 2 },
  { key: "state", label: "State", drops: null },
  { key: "latest", label: "Latest", drops: 1 },
  { key: "act", label: "", drops: null },
];

/** A repo's pieces in run order: events in git's order (a piece with no event after them),
 * then `order`, then id. */
export function runOrder(pieces: readonly PieceRow[]): PieceRow[] {
  return [...pieces].sort((a, b) => {
    if (a.event !== b.event) {
      if (a.event === null) return 1;
      if (b.event === null) return -1;
      return byGitOrder(a.event, b.event);
    }
    return a.order - b.order || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  });
}

/** Each piece's shown name: its name, or its id where two shown pieces share a name. */
export function shownNames(pieces: readonly Pick<PieceRow, "id">[]): Map<string, string> {
  const count = new Map<string, number>();
  const ids = [...new Set(pieces.map((piece) => piece.id))];
  for (const id of ids) count.set(pieceName(id), (count.get(pieceName(id)) ?? 0) + 1);
  return new Map(ids.map((id) => {
    const name = pieceName(id);
    return [id, (count.get(name) ?? 0) > 1 ? id : name];
  }));
}

/** Line one's `where`: each piece by name in run order (`<name> off` for one that is off),
 * `, then its own hook` after the last piece of an event whose own git hook runs after
 * them, then `its own hook <event words>` for each event with no piece but a hook of the
 * user's own. */
export function whereLine(repo: Pick<RepoRow, "pieces" | "events" | "own_hooks">): string {
  const pieces = runOrder(repo.pieces);
  const names = shownNames(pieces);
  const own = new Set(repo.events.filter((event) => event.existing_hook !== null).map((event) => event.event));
  const parts = pieces.map((piece, at) => {
    const name = names.get(piece.id) ?? piece.id;
    let text = piece.enabled ? name : `${name} off`;
    const last = at === pieces.length - 1 || pieces[at + 1].event !== piece.event;
    if (last && piece.event !== null && own.has(piece.event)) text += ", then its own hook";
    return text;
  });
  for (const event of [...repo.own_hooks].sort(byGitOrder)) parts.push(`its own hook ${eventWords(event)}`);
  return parts.join(" · ");
}

/** A need item's short words for its row's fact. */
export function needWords(item: Item): string | null {
  switch (item.source) {
    case "no-module": {
      const event = item.problem?.event ?? "";
      return canRefuse(event) ? `refuses every ${refuseWord(event)}` : "a piece has no module";
    }
    case "refused": return "auto-commit refused";
    case "failed": return "auto-commit failed";
    case "held": return "auto-commit held up";
    case "push": return "can't push";
    case "piece": return "a piece broke";
    case "problem": return item.problem?.code === "unreadable" ? null : "hooks can't run";
    default: return null;
  }
}

/** The row's fact: heavy, the short words of the need its row leads with; else, at normal
 * weight, `the folder is gone`, `can't be read`, `no hooks` (in the list with no piece) or
 * `not in the list` (a project's repo with pieces that isn't). */
export function factOf(repo: RepoRow, items: readonly Item[]): { fact: string | null; heavy: boolean } {
  for (const item of [...items].sort(leadOrder)) {
    if (item.weight !== "need") continue;
    const words = needWords(item);
    if (words !== null) return { fact: words, heavy: true };
  }
  if (repo.problems.some((problem) => problem.code === "gone")) return { fact: "the folder is gone", heavy: false };
  if (repo.problems.some((problem) => problem.code === "unreadable")) return { fact: "can't be read", heavy: false };
  if (repo.indexed && repo.pieces.length === 0) return { fact: "no hooks", heavy: false };
  if (!repo.indexed && repo.pieces.length > 0) return { fact: "not in the list", heavy: false };
  return { fact: null, heavy: false };
}

/** The State cell: a need's short words by the `yours` mark, heavy; `can't be read` by the
 * failed mark; the folder gone, no hooks and not in the list by the off mark; with nothing
 * to say, `in place` by the done mark while a piece is on, else `off` by the off mark. */
export function stateOf(fact: string | null, heavy: boolean, pieces: readonly Pick<PieceRow, "enabled">[]): StateView {
  if (fact !== null && heavy) return { mark: "yours", words: fact, need: true };
  if (fact === "can't be read") return { mark: "failed", words: fact, need: false };
  if (fact !== null) return { mark: "off", words: fact, need: false };
  if (pieces.some((piece) => piece.enabled)) return { mark: "done", words: "in place", need: false };
  return { mark: "off", words: "off", need: false };
}

/** When the committer last pushed one of the spec's branches; null when no push time is
 * known. */
export function lastPushed(spec: Pick<SpecRow, "pushed">): number | null {
  const times = spec.pushed.map((row) => row.at).filter((at): at is number => typeof at === "number");
  return times.length ? Math.max(...times) : null;
}

/** A spec's news: refused or failed since, else its last commit and whether it's pushed.
 * `pushed` only for a spec with a remote, no branch left unpushed and no push failing;
 * otherwise `last pushed <t>` when a push time is known, after the last commit joined by
 * `join`. */
export function specNews(spec: SpecRow, today: string | null, times: Times,
                         { join = ", " }: { join?: string } = {}): string | null {
  const at = (time: number): string => whenWord(time, today, times);
  const commit = spec.last_commit_time === null ? null : `last commit ${at(spec.last_commit_time)}`; // noqa: MX7 -- whenWord calls times.near
  const pushedAt = lastPushed(spec);
  const pushed = pushedAt === null ? null : `last pushed ${at(pushedAt)}`; // noqa: MX7 -- whenWord calls times.near
  const last = commit !== null && pushed !== null ? `${commit}${join}${pushed}` : commit ?? pushed;
  const head = `Auto-commit ${spec.name}: `;
  if (spec.refused_since !== null) return head + [`refused since ${at(spec.refused_since)}`, last].filter(Boolean).join(" · ");
  if (spec.error_since !== null) return head + [`failed since ${at(spec.error_since)}`, last].filter(Boolean).join(" · ");
  if (commit === null) return null;
  const upToDate = spec.remote !== null && spec.unpushed.length === 0 && spec.push_failed.length === 0;
  return head + (upToDate ? `${commit}, pushed` : last);
}

/** One piece of a row's news: its words, and whether it is the news of a need. */
export interface News {
  text: string;
  need: boolean;
}

/** The row's news, led by its heaviest: each open `piece` record's break, and each spec's
 * line, ordered as their items are (`leadOrder`, a break that stops every act first); a spec's line with no item comes after
 * them, newest commit first. A break no item weighs is the news of a need. */
export function weighedNews(repo: RepoRow, names: Map<string, string>, today: string | null, times: Times,
                            items: readonly Item[] = []): News[] {
  const news: { text: string; weight: Weight | null; time: number | null; stops: boolean }[] = [];
  const heaviest = (of: (item: Item) => boolean): Item | undefined => [...items].filter(of).sort(leadOrder)[0];
  for (const record of repo.records) {
    if (record.kind !== "piece") continue;
    const name = record.piece === null ? "a piece" : names.get(record.piece) ?? pieceName(record.piece);
    const time = recordSeconds(record.at);
    const text = time === null ? `${name} broke` : `${name} broke at ${whenWord(time, today, times)}`;
    const item = heaviest((one) => one.record === record);
    news.push({ text, weight: item?.weight ?? "need", time: item?.time ?? time, stops: item !== undefined && stopsEvery(item) });
  }
  for (const spec of repo.specs) {
    const text = specNews(spec, today, times);
    if (text === null) continue;
    const item = heaviest((one) => one.spec === spec);
    news.push({ text, weight: item?.weight ?? null, time: item === undefined ? spec.last_commit_time : item.time,
                stops: false });
  }
  const weighed = (one: { weight: Weight | null }): number => (one.weight === "need" ? 0 : one.weight === "warn" ? 1 : 2);
  return news
    .sort((a, b) => weighed(a) - weighed(b)
      || leadOrder({ weight: "need", time: a.time, stops: a.stops }, { weight: "need", time: b.time, stops: b.stops }))
    .map((one) => ({ text: one.text, need: one.weight === "need" }));
}

/** The row's news as `weighedNews` orders it, its words alone. */
export function newsOf(repo: RepoRow, names: Map<string, string>, today: string | null, times: Times,
                       items: readonly Item[] = []): string[] {
  return weighedNews(repo, names, today, times, items).map((one) => one.text);
}

/** `parts` joined ` · `, or null for none. */
const joined = (parts: readonly string[]): string | null => (parts.length === 0 ? null : parts.join(" · "));

/** One repo's row. */
export function repoRow(repo: RepoRow, { home = null, today = null, times }:
  { home?: string | null; today?: string | null; times: Times }): RowView {
  const items = repoItems(repo, { home, today, times }).sort(itemOrder);
  const { fact, heavy } = factOf(repo, items);
  const names = shownNames([...runOrder(repo.pieces), ...(repo.history?.counts ?? []).map((row) => ({ id: row.piece }))]);
  const news = weighedNews(repo, names, today, times, items);
  const history = historyLatest(repo, names, today, times);
  const latest = news.filter((one) => !one.need).map((one) => one.text);
  if (history !== null) latest.unshift(history);
  const gone = repo.problems.some((problem) => problem.code === "gone");
  return {
    key: repo.root, repo, unindexed: null, name: repoName(repo, home), where: whereLine(repo), fact, factHeavy: heavy,
    state: stateOf(fact, heavy, repo.pieces), latest: joined(latest), hasHistoryNews: history !== null,
    note: joined(news.filter((one) => one.need).map((one) => one.text)), open: true,
    refresh: items.some((item) => item.fix?.refresh === true), add: fact === "not in the list",
    addPiece: fact === "no hooks", gone, items,
  };
}

/** A project's repo with no hooks, drawn as a row of its own. */
export function unindexedRow(project: Unindexed): RowView {
  return { key: project.root, repo: null, unindexed: project, name: project.project, where: "", fact: "no hooks",
           factHeavy: false, state: stateOf("no hooks", false, []), latest: null, hasHistoryNews: false, note: null, open: false,
           refresh: false, add: true, addPiece: false, gone: false, items: [] };
}

const compare = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

/** Repos with a need first, then those with today's history, then quiet ones.
 * Within each of the last two groups: project keys A to Z, then folders A to Z.
 * A gone repo comes last. */
export function rowOrder(a: RowView, b: RowView): number {
  const gone = Number(a.gone) - Number(b.gone);
  if (gone !== 0) return gone;
  const needA = a.items.find((item) => item.weight === "need");
  const needB = b.items.find((item) => item.weight === "need");
  if (needA !== undefined && needB !== undefined) return itemOrder(needA, needB);
  if (needA !== undefined || needB !== undefined) return needA !== undefined ? -1 : 1;
  const folder = (row: RowView): number => Number(row.unindexed === null && row.repo?.project === null);
  return Number(b.hasHistoryNews) - Number(a.hasHistoryNews) || folder(a) - folder(b) || compare(a.name, b.name);
}

/** The `Repos` table: a row per listed repo in `rowOrder`, then the projects with no hooks,
 * A to Z, each a row reading `no hooks`: in the rows themselves with no repo in the list,
 * else in the `No hooks` group after them. Without projects there is neither. */
export function reposView(value: Pick<Repos, "repos" | "today" | "unindexed">,
                          { home = null, times }: { home?: string | null; times: Times }): ReposView {
  const rows = value.repos.map((repo) => repoRow(repo, { home, today: value.today, times }));
  const projects = [...(value.unindexed ?? [])].sort((a, b) => compare(a.project, b.project));
  if (!value.repos.some((repo) => repo.indexed)) {
    rows.push(...projects.map(unindexedRow));
    return { rows: rows.sort(rowOrder), noHooks: null };
  }
  rows.sort(rowOrder);
  if (projects.length === 0) return { rows, noHooks: null };
  return { rows, noHooks: { label: NO_HOOKS, rows: projects.map(unindexedRow) } };
}

/** The `No hooks` group's rows as drawn: past `NO_HOOKS_PAST`, the first five while the rest
 * are folded (`all` unset), and the last line, `<n> more` with `Show` or `Hide`; with five
 * or fewer, every row and no line. */
export function noHooksShown(noHooks: Pick<NoHooks, "rows">, { all }: { all: boolean }): { rows: RowView[]; more: string | null } {
  const rows = noHooks.rows;
  if (rows.length <= NO_HOOKS_PAST) return { rows: [...rows], more: null };
  return { rows: all ? [...rows] : rows.slice(0, NO_HOOKS_PAST), more: `${rows.length - NO_HOOKS_PAST} more` };
}

/** The page header's summary line: with no item, the verdict's words, by the done mark when
 * every repo runs its hooks; with something to say, how many repos are in the list and how
 * many pieces they hold. The page puts the time of the read at its end. */
export function headerOf(verdictOf: Pick<Verdict, "head" | "rest" | "needs" | "warnings">,
                         repos: readonly Pick<RepoRow, "indexed" | "pieces">[]): { done: boolean; text: string } {
  if (verdictOf.needs + verdictOf.warnings === 0) {
    return { done: verdictOf.head === EVERY_REPO,
             text: verdictOf.rest === null ? verdictOf.head : `${verdictOf.head} · ${verdictOf.rest}` };
  }
  const listed = repos.filter((repo) => repo.indexed);
  const pieces = listed.reduce((sum, repo) => sum + repo.pieces.length, 0);
  return { done: false, text: `${counted(listed.length, "repo")} · ${counted(pieces, "piece")}` };
}

/** The verdict's head when nothing needs the user and a repo is in place. */
export const EVERY_REPO = "Every repo runs its hooks.";
