// Loadout's Pi extension: it starts loadout's hook runner for the hooks and permission
// rules its data file names and applies the runner's answers. It reads no rules,
// matchers or tool names of its own; the data file beside it names the runner, the
// hook table, and for each event the hooks and the Pi tools each is started for.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { StringDecoder } from "node:string_decoder";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

type Hook = {
  name: string;
  event: string;
  pi_event: string;
  runner: string;
  table: string;
  tools?: string[];
  timeout_s?: number;
};
type Data = {
  hooks?: Record<string, Hook[] | { descriptors?: Hook[] }>;
  rules?: Record<string, { runner: string; table: string }>;
};
type Answer = Record<string, unknown>;

const DATA_FILE = "moxi-loadout.json";
const CUSTOM_TYPE = "moxi-loadout";
// The runner's answer fields for each Claude event, as loadout's runner builds them.
const ANSWER_FIELDS: Record<string, string[]> = {
  PostCompact: [],
  PostToolUse: ["additionalContext", "updatedToolOutput"],
  PostToolUseFailure: ["additionalContext", "updatedToolOutput"],
  PreCompact: ["additionalContext", "reason"],
  PreToolUse: ["additionalContext", "decision", "reason", "updatedInput"],
  SessionEnd: [],
  SessionStart: ["additionalContext"],
  Stop: ["additionalContext", "reason"],
  UserPromptSubmit: ["additionalContext", "reason"],
};
const SHELLS = ["bash", "powershell"];

export default function (pi: ExtensionAPI) {
  const here = dirname(fileURLToPath(import.meta.url));
  let data: Data | null = null;
  let dataFault = "";
  try {
    const parsed: unknown = JSON.parse(readFileSync(join(here, DATA_FILE), "utf8"));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      dataFault = "loadout's Pi data file isn't an object";
    } else {
      // Each part stands by itself: a missing part is no hooks or no rules, and a
      // part of the wrong type is a fault that leaves the other part standing.
      data = parsed as Data;
      const faults: string[] = [];
      if (data.hooks !== undefined
          && (typeof data.hooks !== "object" || data.hooks === null
              || Array.isArray(data.hooks))) {
        faults.push("its hooks aren't an object");
        data = { ...data, hooks: undefined };
      }
      if (data.rules !== undefined
          && (typeof data.rules !== "object" || data.rules === null
              || Array.isArray(data.rules))) {
        faults.push("its rules aren't an object");
        data = { ...data, rules: undefined };
      }
      if (faults.length) {
        dataFault = `loadout's Pi data file: ${faults.join("; ")}`;
      }
    }
  } catch (exc) {
    dataFault = `loadout's Pi data file can't be read (${String(exc)})`;
  }
  let warned = false;
  let stopActive = false;
  const pending = new Map<string, string[]>();

  // Showing a line never throws: a limit already received is applied first and a
  // fault in the dialog or console must not discard it or escape a handler.
  function warn(ctx: any, line: string) {
    if (warned) return;
    warned = true;
    show(ctx, line);
  }
  function show(ctx: any, line: string) {
    try {
      if (ctx?.hasUI && ctx.ui?.notify) ctx.ui.notify(line, "warning");
      else console.error(line);
    } catch { /* the answer already in hand stands */ }
  }
  const shownFaults = new Set<string>();
  function showFault(ctx: any, line: string) {
    if (shownFaults.has(line)) return;
    shownFaults.add(line);
    show(ctx, line);
  }
  function noteDataFault(ctx: any) {
    if (dataFault) warn(ctx, `moxi-loadout: ${dataFault}; the call goes on`);
  }
  function hooksFor(piEvent: string, event: string, toolName?: string): Hook[] {
    if (!data?.hooks) return [];
    return Object.values(data.hooks)
      .flatMap((value) => Array.isArray(value) ? value : value?.descriptors ?? [])
      .filter((hook) => hook.pi_event === piEvent && hook.event === event
        && (!toolName || !hook.tools || hook.tools.length === 0
            || hook.tools.includes(toolName)));
  }
  function base(ctx: any, extra: Record<string, unknown>): Record<string, unknown> {
    return {
      session_id: ctx?.sessionManager?.getSessionId?.() ?? null,
      transcript_path: ctx?.sessionManager?.getSessionFile?.() ?? null,
      cwd: ctx?.cwd ?? process.cwd(),
      session_dir: ctx?.sessionManager?.getCwd?.() ?? ctx?.cwd ?? process.cwd(),
      ...extra,
    };
  }

  // Starts the runner once. A runner that is gone, can't be read, hangs or answers
  // with a field this extension doesn't know is a fault: the call goes on and the
  // person sees one warning a session. Its own line on stderr is shown as it came.
  function runRunner(runner: string, table: string, name: string,
                     payload: Record<string, unknown>, timeoutS: number,
                     ctx: any, capMs?: number): Promise<Answer | null> {
    return new Promise((resolve) => {
      if (!runner || !table) {
        warn(ctx, `moxi-loadout: ${dataFault || "loadout's Pi data file is missing"}`);
        resolve(null);
        return;
      }
      let child: ReturnType<typeof spawn>;
      try {
        child = spawn(runner, ["pi", table, name], {
          shell: false,
          detached: process.platform !== "win32",
          stdio: ["pipe", "pipe", "pipe"],
        });
      } catch (exc) {
        warn(ctx, `moxi-loadout: the hook runner can't be started (${String(exc)})`);
        resolve(null);
        return;
      }
      let stdout = "";
      let stderr = "";
      const outDecoder = new StringDecoder("utf8");
      const errDecoder = new StringDecoder("utf8");
      let settled = false;
      const kill = () => {
        try {
          if (process.platform !== "win32" && child.pid) process.kill(-child.pid, "SIGKILL");
          else child.kill("SIGKILL");
        } catch { try { child.kill("SIGKILL"); } catch { /* already gone */ } }
      };
      const done = (answer: Answer | null) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        ctx?.signal?.removeEventListener?.("abort", kill);
        resolve(answer);
      };
      const timer = setTimeout(() => {
        kill();
        warn(ctx, "moxi-loadout: the hook runner didn't answer in time; the call goes on");
        done(null);
      }, capMs ?? (timeoutS + 2) * 1000);
      ctx?.signal?.addEventListener?.("abort", kill);
      child.stdin?.on("error", () => { /* the runner is gone; close settles it */ });
      child.stdout?.on("data", (chunk) => { stdout += outDecoder.write(chunk); });
      child.stderr?.on("data", (chunk) => { stderr += errDecoder.write(chunk); });
      child.on("error", (exc) => {
        warn(ctx, `moxi-loadout: the hook runner can't be started (${String(exc)})`);
        done(null);
      });
      child.on("close", (code) => {
        stdout += outDecoder.end();
        stderr += errDecoder.end();
        if (code === 1) {
          const line = stderr.trim().split("\n").filter(Boolean).pop();
          if (line) showFault(ctx, line);
          done(null);
          return;
        }
        if (code !== 0) {
          warn(ctx, `moxi-loadout: the hook runner ended with code ${String(code)}; `
            + "the call goes on");
          done(null);
          return;
        }
        if (!stdout.trim()) { done({}); return; }
        let answer: Answer;
        try {
          answer = JSON.parse(stdout) as Answer;
        } catch {
          warn(ctx, "moxi-loadout: the hook runner's answer doesn't read; the call goes on");
          done(null);
          return;
        }
        done(answer && typeof answer === "object" ? answer : {});
      });
      try {
        child.stdin?.end(JSON.stringify(payload));
      } catch { /* the runner is gone; close says so */ }
    });
  }

  async function runHooks(list: Hook[], payload: Record<string, unknown>, ctx: any,
                          event: string): Promise<Answer[]> {
    const known = ANSWER_FIELDS[event] ?? [];
    const out: Answer[] = [];
    const answers = await Promise.all(list.map((hook) =>
      runRunner(hook.runner, hook.table, hook.name,
                { ...payload, hook_event_name: hook.event },
                hook.timeout_s ?? 600, ctx,
                event === "SessionEnd" ? 1400 : undefined)));
    for (const answer of answers) {
      if (!answer) continue;
      const unknown = Object.keys(answer).filter((key) => !known.includes(key));
      if (unknown.length) {
        warn(ctx, `moxi-loadout: the hook runner's answer holds a field this extension `
          + `doesn't know (${unknown[0]}); it was left out`);
      }
      out.push(Object.fromEntries(Object.entries(answer)
        .filter(([key]) => known.includes(key))));
    }
    return out;
  }

  pi.on("tool_call", async (event: any, ctx: any) => {
    // A limit already in hand is never lost to a later fault of this extension's.
    let deny = "";
    let ask = "";
    let changed: Record<string, unknown> | null = null;
    let changedText = "";
    let conflict = false;
    const contexts: string[] = [];
    try {
      noteDataFault(ctx);
      const payload = base(ctx, {
        tool_name: event.toolName, tool_input: event.input,
        tool_use_id: event.toolCallId,
      });
      const answers = await runHooks(
        hooksFor("tool_call", "PreToolUse", event.toolName), payload, ctx, "PreToolUse");
      for (const answer of answers) {
        if (typeof answer.additionalContext === "string" && answer.additionalContext) {
          contexts.push(answer.additionalContext);
        }
        if (answer.decision === "deny") {
          deny ||= String(answer.reason || "A hook refused the call");
        } else if (answer.decision === "ask") {
          ask ||= String(answer.reason || "A hook asks for approval");
        }
        if (answer.updatedInput && typeof answer.updatedInput === "object") {
          const text = JSON.stringify(answer.updatedInput);
          if (changed && text !== changedText) conflict = true;
          changed = answer.updatedInput as Record<string, unknown>;
          changedText = text;
        }
      }
      if (conflict) {
        deny ||= "Two hooks changed this call's input in different ways, so loadout "
          + "refuses the call";
      }
      if (!deny && changed) {
        for (const key of Object.keys(event.input)) delete event.input[key];
        Object.assign(event.input, changed);
      }
      const ruleTarget = !deny && data?.rules
        ? Object.values(data.rules)[0] : undefined;
      if (ruleTarget && SHELLS.includes(event.toolName)) {
        const rule = await runRunner(ruleTarget.runner, ruleTarget.table, "_rules",
          base(ctx, {
            tool_name: event.toolName,
            tool_input: { command: event.input?.command },
            tool_use_id: event.toolCallId,
          }), 600, ctx);
        if (rule?.decision === "deny") deny ||= String(rule.reason || "A permission rule refuses the call");
        else if (rule?.decision === "ask") ask ||= String(rule.reason || "A permission rule asks");
      }
    } catch (exc) {
      if (!deny && !ask) {
        warn(ctx, `moxi-loadout: ${String(exc)}`);
        return undefined;
      }
    }
    if (deny) {
      const reason = [deny, ...contexts].filter(Boolean).join("\n");
      return { block: true, reason, terminate: true };
    }
    if (ask) {
      const subject = typeof event.input?.command === "string" ? event.input.command
        : typeof event.input?.path === "string" ? event.input.path : "";
      if (!ctx?.hasUI) {
        return { block: true, terminate: true,
                 reason: `${ask}. Nobody could be asked, so loadout refuses the call.` };
      }
      let ok = false;
      if (!ctx?.signal?.aborted) {
        try {
          ok = await ctx.ui.confirm("Loadout asks",
            `${event.toolName}${subject ? `: ${subject}` : ""}\n${ask}`,
            { signal: ctx?.signal });
        } catch { ok = false; }
      }
      if (ctx?.signal?.aborted) ok = false;
      if (!ok) return { block: true, reason: ask, terminate: true };
    }
    if (contexts.length) pending.set(event.toolCallId, contexts);
    return undefined;
  });

  pi.on("tool_result", async (event: any, ctx: any) => {
    try {
      noteDataFault(ctx);
      const claudeEvent = event.isError ? "PostToolUseFailure" : "PostToolUse";
      const answers = await runHooks(hooksFor("tool_result", claudeEvent, event.toolName),
        base(ctx, {
          tool_name: event.toolName, tool_input: event.input,
          tool_use_id: event.toolCallId, content: event.content,
          is_error: event.isError === true,
        }), ctx, claudeEvent);
      const texts = [...(pending.get(event.toolCallId) ?? [])];
      pending.delete(event.toolCallId);
      let updated: string | null = null;
      for (const answer of answers) {
        if (typeof answer.additionalContext === "string" && answer.additionalContext) {
          texts.push(answer.additionalContext);
        }
        if (typeof answer.updatedToolOutput === "string" && updated === null) {
          updated = answer.updatedToolOutput;
        }
      }
      if (!texts.length && updated === null) return undefined;
      const original = Array.isArray(event.content) ? event.content : [];
      const content = updated !== null
        ? [{ type: "text", text: updated },
           ...original.filter((part: any) => part?.type !== "text"),
           ...texts.map((text) => ({ type: "text", text }))]
        : [...original, ...texts.map((text) => ({ type: "text", text }))];
      const patch: Record<string, unknown> = { content };
      if (event.structuredContent !== undefined) {
        patch.structuredContent = event.structuredContent;
      }
      return patch;
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
      return undefined;
    }
  });

  pi.on("input", async (event: any, ctx: any) => {
    if (event.source === "extension") return undefined;
    try {
      noteDataFault(ctx);
      const answers = await runHooks(hooksFor("input", "UserPromptSubmit"),
        base(ctx, { text: event.text ?? "" }), ctx, "UserPromptSubmit");
      for (const answer of answers) {
        if (typeof answer.reason === "string" && answer.reason) {
          show(ctx, answer.reason);
          return { action: "handled" };
        }
      }
      const texts = answers.map((a) => a.additionalContext)
        .filter((text): text is string => typeof text === "string" && !!text);
      if (texts.length) {
        pi.sendMessage({ customType: CUSTOM_TYPE, content: texts.join("\n"),
                         display: false }, { triggerTurn: false });
      }
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
    }
    return undefined;
  });

  async function sessionContexts(list: Hook[], payload: Record<string, unknown>,
                                 ctx: any): Promise<void> {
    const answers = await runHooks(list, payload, ctx, "SessionStart");
    const texts = answers.map((a) => a.additionalContext)
      .filter((text): text is string => typeof text === "string" && !!text);
    if (texts.length) {
      pi.sendMessage({ customType: CUSTOM_TYPE, content: texts.join("\n"),
                       display: false }, { triggerTurn: false });
    }
  }

  pi.on("session_start", async (event: any, ctx: any) => {
    if (event.reason === "reload") return;
    try {
      await sessionContexts(hooksFor("session_start", "SessionStart"),
        base(ctx, { value: event.reason ?? "" }), ctx);
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
    }
  });

  pi.on("session_compact", async (event: any, ctx: any) => {
    try {
      await sessionContexts(hooksFor("session_compact", "SessionStart"),
        base(ctx, { value: "compact" }), ctx);
      await runHooks(hooksFor("session_compact", "PostCompact"),
        base(ctx, { value: event.reason ?? "" }), ctx, "PostCompact");
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
    }
  });

  pi.on("session_shutdown", async (event: any, ctx: any) => {
    if (event.reason === "reload") return;
    try {
      await runHooks(hooksFor("session_shutdown", "SessionEnd"),
        base(ctx, { value: event.reason ?? "" }), ctx, "SessionEnd");
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
    }
  });

  pi.on("agent_before_settle", async (event: any, ctx: any) => {
    try {
      const answers = await runHooks(hooksFor("agent_before_settle", "Stop"),
        base(ctx, { stop_hook_active: stopActive }), ctx, "Stop");
      const reason = answers.map((a) => a.reason)
        .find((text): text is string => typeof text === "string" && !!text);
      const texts = answers.map((a) => a.additionalContext)
        .filter((text): text is string => typeof text === "string" && !!text);
      if (!reason && !texts.length) {
        stopActive = false;
        return undefined;
      }
      // Only a Stop limit asks Pi to continue; context alone is added and the
      // turn settles, so it cannot start a continuation on every settle.
      if (!reason) {
        return {
          entries: [...(event.entries ?? []), {
            type: "custom_message", customType: CUSTOM_TYPE,
            content: texts.join("\n"), display: false,
          }],
        };
      }
      stopActive = true;
      return {
        entries: [...(event.entries ?? []), {
          type: "custom_message", customType: CUSTOM_TYPE,
          content: [reason, ...texts].filter(Boolean).join("\n"), display: false,
        }],
        continue: true,
      };
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
      return undefined;
    }
  });

  pi.on("session_before_compact", async (event: any, ctx: any) => {
    try {
      const answers = await runHooks(hooksFor("session_before_compact", "PreCompact"),
        base(ctx, { value: event.reason ?? "" }), ctx, "PreCompact");
      for (const answer of answers) {
        if (typeof answer.additionalContext === "string" && answer.additionalContext) {
          warn(ctx, "moxi-loadout: text a PreCompact hook adds for the summary is "
            + "lost in Pi");
        }
        if (typeof answer.reason === "string" && answer.reason) return { cancel: true };
      }
    } catch (exc) {
      warn(ctx, `moxi-loadout: ${String(exc)}`);
    }
    return undefined;
  });
}
