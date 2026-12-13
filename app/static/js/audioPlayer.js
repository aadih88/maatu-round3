// Wraps a plain <audio> element with a custom-styled play/pause + seek bar,
// instead of the bare native widget. The underlying <audio> element is kept
// in the DOM and fully functional (currentTime, play(), pause(), events all
// still work) -- this only adds a visual layer, so existing code that reads
// player.currentTime etc. keeps working unchanged.

function formatTime(s) {
  if (!isFinite(s) || s < 0) s = 0;
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${String(sec).padStart(2, '0')}`;
}

function enhanceAudio(audioEl, opts) {
  const variant = (opts && opts.variant) || 'default';
  audioEl.removeAttribute('controls');
  audioEl.style.display = 'none';

  const wrap = document.createElement('div');
  wrap.className = `audio-player audio-player--${variant}`;
  wrap.innerHTML = `
    <button type="button" class="audio-toggle" aria-label="Play">${icon('play', 16)}</button>
    <div class="audio-track"><div class="audio-fill"></div></div>
    <span class="audio-time">0:00 / 0:00</span>
  `;
  audioEl.insertAdjacentElement('afterend', wrap);

  const toggleBtn = wrap.querySelector('.audio-toggle');
  const track = wrap.querySelector('.audio-track');
  const fill = wrap.querySelector('.audio-fill');
  const timeEl = wrap.querySelector('.audio-time');

  function setToggleIcon() {
    toggleBtn.setAttribute('aria-label',audioEl.paused ? 'Play' : 'Pause');
    toggleBtn.innerHTML = audioEl.paused ? icon('play', 16) : icon('pause', 16);
  }

  toggleBtn.addEventListener('click', async () => {
    if (!audioEl.paused) { audioEl.pause(); return; }
    toggleBtn.disabled = true;
    try {
      // Recheck the grant before replaying media already buffered by the browser.
      const source = audioEl.getAttribute('src') || '';
      const lesson = source.match(/^\/api\/lessons\/(studio_[0-9a-f]{32})\//);
      if (lesson) {
        const current = await fetch('/api/lessons/' + lesson[1], {cache: 'no-store'});
        if (!current.ok) throw Error('Lesson withdrawn or unavailable');
      }
      await audioEl.play();
    } catch { timeEl.textContent = 'Unavailable · retry'; }
    finally { toggleBtn.disabled = false; }
  });
  audioEl.addEventListener('play', setToggleIcon);
  audioEl.addEventListener('pause', setToggleIcon);
  audioEl.addEventListener('ended', setToggleIcon);

  track.tabIndex = 0;
  track.setAttribute('role','slider');
  track.setAttribute('aria-label','Playback position');
  track.setAttribute('aria-valuemin','0');
  track.setAttribute('aria-valuemax','100');
  track.setAttribute('aria-valuenow','0');
  track.onkeydown = event => {
    if (!Number.isFinite(audioEl.duration)) return;
    const time = {ArrowLeft:audioEl.currentTime-1,ArrowRight:audioEl.currentTime+1,Home:0,End:audioEl.duration}[event.key];
    if (time === undefined) return;
    event.preventDefault();
    audioEl.currentTime = Math.max(0,Math.min(audioEl.duration,time));
  };
  function updateProgress() {
    const dur = audioEl.duration || 0;
    const pct = dur ? (audioEl.currentTime / dur) * 100 : 0;
    track.setAttribute('aria-valuenow',String(Math.round(pct)));
    track.setAttribute('aria-valuetext',formatTime(audioEl.currentTime));
    fill.style.width = `${pct}%`;
    timeEl.textContent = `${formatTime(audioEl.currentTime)} / ${formatTime(dur)}`;
  }
  audioEl.addEventListener('timeupdate', updateProgress);
  audioEl.addEventListener('loadedmetadata', updateProgress);

  track.addEventListener('click', (e) => {
    const rect = track.getBoundingClientRect();
    const pct = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    if (audioEl.duration) audioEl.currentTime = pct * audioEl.duration;
  });

  return wrap;
}
