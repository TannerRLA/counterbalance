// Keep the screen on while the page is open, so alerts can be seen and heard on a counter-top tablet.
// Chrome only offers this on HTTPS. It releases the lock whenever the page is hidden, so ask again on return.
(function () {
  if (!('wakeLock' in navigator)) return;
  var lock = null;
  async function hold() {
    if (lock || document.visibilityState !== 'visible') return;
    try {
      lock = await navigator.wakeLock.request('screen');
      lock.addEventListener('release', function () { lock = null; });
    } catch (e) { lock = null; }            // refused (battery saver, no permission): try again on the next touch
  }
  document.addEventListener('visibilitychange', hold);
  ['touchstart', 'click'].forEach(function (ev) { document.addEventListener(ev, hold, { passive: true }); });
  hold();
})();
