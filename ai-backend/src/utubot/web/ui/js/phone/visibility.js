// The page's screen loop long-polls the server while the page is shown; a hidden page (another tab, the shell paused it)
// must stop it and start it again when shown. This helper reports real changes of `doc.hidden` only.

export function watchVisibility(doc, { onHidden, onVisible }) {
  let last = doc.hidden;
  const onChange = () => {
    if (doc.hidden === last) return;
    last = doc.hidden;
    if (doc.hidden) onHidden();
    else onVisible();
  };
  doc.addEventListener("visibilitychange", onChange);
  return () => doc.removeEventListener("visibilitychange", onChange);
}