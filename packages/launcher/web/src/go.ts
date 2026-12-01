// Following one of the launcher's links from a component on Home: another module's page
// through `navigate`, or an address on Home itself (`onHome`: a launch's row of the
// Launches list, or the list) written in place of Home's own, which the shell takes as the
// same page, with a `hashchange` to tell the list, which a written address does not send.
// Where Home is not the page shown, an address on Home is gone to as any other page.

import { navigate, setAddress } from "/m/ui/client.js";

import { onHome } from "./running-model.ts";
import type { Place } from "./running-model.ts";

/** Goes to `where`. */
export function go(where: Place): void {
  if (onHome(where)) {
    try {
      setAddress(where.module, where.route);
      dispatchEvent(new HashChangeEvent("hashchange"));
      return;
    } catch {
      // Home is not the page shown.
    }
  }
  navigate(where.module, where.route);
}
