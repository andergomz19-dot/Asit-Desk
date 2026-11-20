let iconPlayback = 0;
function bindIcons(container) {
for (const wrap of container.querySelectorAll('.icon-3d-wrap')) {
  const control = wrap.closest('a,button,summary,label,article') || wrap;
  const animated = wrap.querySelector('.icon-anim');
  let playback = 0;
  let timer;
  function stop() {
    playback++;
    clearTimeout(timer);
    wrap.classList.remove('icon-playing');
    animated.removeAttribute('src');
  }
  async function start() {
    stop();
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const current = playback;
    try {
      // A distinct same-origin URL restarts the GIF under the portal's CSP.
      animated.src = animated.dataset.src + '?play=' + (++iconPlayback);
      await animated.decode();
      if (playback === current) wrap.classList.add('icon-playing');
    } catch {
      if (playback === current) stop();
    }
  }
  control.addEventListener('pointerenter', event => {
    if (event.pointerType !== 'touch') start();
  });
  control.addEventListener('pointerleave', stop);
  control.addEventListener('focus', () => { if (control.matches(':focus-visible')) start(); });
  control.addEventListener('blur', stop);
  control.addEventListener('touchstart', () => {
    start();
    timer = setTimeout(stop, 1500);
  }, {passive:true});
}


}
bindIcons(document);
