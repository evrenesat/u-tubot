/**
 * The one path to the extension's words: `t(key, ...args)` reads the bundled copy of `_locales/en/messages.json`, so the
 * content script, the pages and the unit tests all say the same thing. A key that is not in the file comes back as itself,
 * and a unit test fails on any key used in `src/` that the file does not hold. `$1`, `$2` take the arguments in order; a
 * placeholder with no argument is left as it is, so a missing argument is visible and not silently empty.
 *
 * These are the client's own words. A message or an error the server wrote always wins over them (see `statetext.js`).
 */
import messages from "../../_locales/en/messages.json" with { type: "json" };

const PLACEHOLDER = /\$(\d+)/g;

function messageOf(entry) {
  return typeof entry === "string" ? entry : entry?.message;
}

export function t(key, ...args) {
  const message = messageOf(messages[key]);

  if (!message) {
    return key;
  }

  if (!args.length) {
    return message;
  }

  return message.replace(PLACEHOLDER, (placeholder, index) => {
    const value = args[Number(index) - 1];
    return value === undefined ? placeholder : String(value);
  });
}
