/** Gives a container its children in order, leaving a focused child connected. */
export function arrangeChildren(parent: Element, children: readonly Element[]): void {
  const wanted = new Set(children);
  for (const child of [...parent.children]) if (!wanted.has(child)) child.remove();
  const active = document.activeElement;
  let next: Element | null = null;
  for (const child of [...children].reverse()) {
    if (!child.contains(active) && (child.parentElement !== parent || child.nextElementSibling !== next)) {
      parent.insertBefore(child, next);
    }
    next = child;
  }
}
