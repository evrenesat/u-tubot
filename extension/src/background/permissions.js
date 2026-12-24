/**
 * Host-permission helpers. `permissions.request` runs only directly inside a click handler (never after an await);
 * a refused request stores nothing.
 */
import { permissionsContains, permissionsRemove, permissionsRequest } from "../shared/api.js";
import { SetupError } from "./setup.js";

/**
 * The match pattern a URL needs permission for: the scheme and host, without the port (match patterns cover every
 * port of the host) and with every path below it.
 */
export function originPattern(url) {
  let parsed;

  try {
    parsed = new URL(url);
  } catch {
    throw new SetupError(`Not a valid address: ${url}`);
  }

  const host = parsed.hostname.toLowerCase();

  return `${parsed.protocol}//${host}/*`;
}

export function hasOrigins(origins) {
  return permissionsContains(origins);
}

export function requestOrigins(origins) {
  return permissionsRequest(origins);
}

export function removeOrigins(origins) {
  return permissionsRemove(origins);
}
