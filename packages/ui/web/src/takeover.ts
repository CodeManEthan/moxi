// The shell's hold on a phone tab that another gateway worker controls. The start
// registers `/sw.js` and waits for it to take the tab before it sends a fetch of its own:
// each fetch would start the old worker again, which keeps `/sw.js` waiting, and `/sw.js`
// loads the tab again when it takes it, cutting whatever the shell had started. The hold
// has no timer: it ends on the first of its four ends (`HoldEnd`), and a `register` whose
// fetch of the worker never settles ends nothing. The hold is no defence: it only delays
// the shell's own fetches.

/** Why a hold ended: the tab's controller changed (`controller`), the worker the
 * `register` call installs went redundant (`redundant`), the call rejected or threw
 * (`refused`), or the gateway's worker is active and activated while the first controller
 * still controls the tab, so a registration of a narrower scope keeps it (`narrower`). */
export type HoldEnd = "controller" | "narrower" | "redundant" | "refused";

/** The parts of a worker the hold reads. */
export interface HeldWorker {
  readonly scriptURL: string;
  readonly state: string;
  addEventListener(type: "statechange", fn: () => void): void;
}

/** The parts of a registration the hold reads. */
export interface HeldRegistration {
  readonly installing: HeldWorker | null;
  readonly waiting: HeldWorker | null;
  readonly active: HeldWorker | null;
}

/** The parts of a service worker container the hold uses. */
export interface HeldContainer {
  readonly controller: HeldWorker | null;
  addEventListener(type: "controllerchange", fn: () => void): void;
}

/** What the hold sees when it looks: the tab's controller now and at the start, the
 * worker the `register` call installs, and the registration's active worker. */
export interface HoldView {
  readonly controller: HeldWorker | null;
  readonly first: HeldWorker;
  readonly fresh: { readonly state: string } | null;
  readonly active: { readonly scriptURL: string; readonly state: string } | null;
}

/** Whether a start whose tab's controller is `controller` holds: when that controller is
 * a worker at a script URL other than `own`, the gateway worker's absolute URL. */
export function holds(controller: { readonly scriptURL: string } | null, own: string): boolean {
  return controller !== null && controller.scriptURL !== own;
}

/** The end `view` shows, or null while the hold goes on. A changed controller comes
 * first, then the installed worker gone redundant, then `own` active and activated under
 * the first controller. */
export function endOf(view: HoldView, own: string): HoldEnd | null {
  if (view.controller !== view.first) return "controller";
  if (view.fresh !== null && view.fresh.state === "redundant") return "redundant";
  if (view.active !== null && view.active.scriptURL === own && view.active.state === "activated") return "narrower";
  return null;
}

/** Holds the tab whose controller is `first`: attaches the `controllerchange` listener,
 * only then calls `register` (which registers the worker at `own`), and resolves with the
 * first end. When `register` resolves, the hold reads the controller again and watches
 * the registration's `installing` or `waiting` worker and its `active` one. */
export function hold(container: HeldContainer, first: HeldWorker, own: string,
                     register: () => Promise<HeldRegistration>): Promise<HoldEnd> {
  return new Promise((done) => {
    let ended = false;
    const end = (why: HoldEnd | null): void => {
      if (why === null || ended) return;
      ended = true;
      done(why);
    };
    container.addEventListener("controllerchange", () => end("controller"));
    let call: Promise<HeldRegistration>;
    try {
      call = register();
    } catch {
      end("refused");
      return;
    }
    call.then((reg) => {
      const fresh = reg.installing ?? reg.waiting;
      const look = (): void => end(endOf({ controller: container.controller, first, fresh, active: reg.active }, own));
      fresh?.addEventListener("statechange", look);
      if (reg.active !== null && reg.active !== fresh) reg.active.addEventListener("statechange", look);
      look();
    }, () => end("refused"));
  });
}
