// Registers the offline shell, which also makes the app installable.
// docs/frontend/pwa.md.
export function registerServiceWorker() {
  if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return
  window.addEventListener("load", () => {
    // A refusal (private mode, blocked storage) leaves a normal website.
    navigator.serviceWorker.register("/sw.js").catch(() => {})
  })
}
