// The page's one toast line. `attach()` returns the element (made once, at first use); each message replaces the text and
// leaves after its own time in milliseconds, unless another message comes first.

export function createToast(attach) {
  let el = null;
  let timer = null;
  return (message, ms) => {
    if (!el) el = attach();
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(timer);
    timer = setTimeout(() => el.classList.remove("show"), ms);
  };
}
