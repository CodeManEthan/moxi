/** The input types the keyboard readers treat as text fields. */
const TEXT_INPUTS = new Set([
  "date",
  "datetime-local",
  "email",
  "month",
  "number",
  "password",
  "search",
  "tel",
  "text",
  "time",
  "url",
  "week",
]);

/** Whether `node` is a field the user types in. */
export function isTextField(node: Element | null): boolean {
  if (node instanceof HTMLTextAreaElement || node instanceof HTMLSelectElement) return true;
  if (node instanceof HTMLInputElement) return TEXT_INPUTS.has(node.type);
  return node instanceof HTMLElement && node.isContentEditable;
}
