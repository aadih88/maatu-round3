// Listen Mode: hands-free sequencer. Per phrase: for each overlapping
// word-pair, play it, beep (start-of-turn), leave a silent gap to repeat,
// then sound a second, lower double-beep (end-of-turn) before moving on;
// after all pairs in the phrase, replay the full phrase once; then move to
// the next phrase. Only the elder's own audio plus two short tones -- no
// synthesised speech anywhere (CLAUDE.md rule 5). The two tones are
// deliberately different (pitch and count) so they're easy to tell apart
// with eyes closed -- user testing found a single ambiguous beep left
// people unsure when their turn started and ended.
//
// Pause takes effect at the next clean step boundary (after the current
// clip/gap finishes), not mid-clip. Clips and gaps are short (a few
// seconds), so this stays responsive without the complexity of mid-audio
// cancellation.

function playTones(freq, count, toneMs) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const gapMs = 70;
    for (let i = 0; i < count; i += 1) {
      const startAt = ctx.currentTime + (i * (toneMs + gapMs)) / 1000;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      osc.connect(gain);
      gain.connect(ctx.destination);
      gain.gain.setValueAtTime(0.15, startAt);
      gain.gain.exponentialRampToValueAtTime(0.0001, startAt + toneMs / 1000);
      osc.start(startAt);
      osc.stop(startAt + toneMs / 1000);
    }
    setTimeout(() => ctx.close(), count * (toneMs + gapMs) + 50);
  } catch (e) {
    // Web Audio unavailable -- Listen Mode still works, just silently
    // skips the turn-taking tone.
  }
}

// Start-of-turn: one higher beep -- "your turn, say it now".
function playBeep() {
  playTones(880, 1, 250);
}

// End-of-turn: two lower beeps -- "turn's over, listen for the next one".
// Deliberately a different pitch and count from the start beep so the two
// are easy to tell apart with eyes closed.
function playEndTone() {
  playTones(440, 2, 140);
}

function speakingWindowMs(durationMs, pace = 1.75) {
  const reference = Number.isFinite(durationMs) ? Math.max(0, durationMs) : 0;
  const multiplier = pace === 2.5 ? 2.5 : 1.75;
  return Math.max(5000, reference * multiplier + 2000);
}

function waitForGap(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(Error('Stopped'));
    const cancel = () => { clearTimeout(timer); reject(Error('Stopped')); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, ms);
    signal.addEventListener('abort', cancel, {once: true});
  });
}

function playAudioEl(el, src, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(Error('Stopped'));
    let settled = false;
    const clean = () => {
      settled = true;
      clearTimeout(timer);
      el.removeEventListener('ended', ended);
      el.removeEventListener('error', failed);
      signal.removeEventListener('abort', failed);
    };
    const ended = () => { clean(); resolve(); };
    const failed = () => { if (settled) return; clean(); el.pause(); reject(Error('Playback interrupted')); };
    const timer = setTimeout(failed, 90000);
    signal.addEventListener('abort', failed, {once: true});
    el.addEventListener('ended', ended);
    el.addEventListener('error', failed);
    el.src = src;
    el.play().catch(failed);
  });
}

class ListenModeController {
  constructor(options) {
    Object.assign(this, options);
    this.steps = this._buildSteps();
  }

  _buildSteps() {
    const steps = [];
    this.listenData.forEach((phrase, pIdx) => {
      phrase.pairs.forEach((pair, i) => {
        steps.push({ type: 'pair', phraseIdx: pIdx, pair, label: `Phrase ${pIdx + 1}, pair ${i + 1} of ${phrase.pairs.length}` });
      });
      steps.push({ type: 'phrase', phraseIdx: pIdx, phrase, label: `Phrase ${pIdx + 1} (full replay)` });
    });
    return steps;
  }

  start() { this.stepIndex = 0; return this.resume(); }
  stop() { this.run?.abort(); this.playerEl.pause(); }
  pause() { this.stop(); }

  async resume() {
    this.stop();
    this.run = new AbortController();
    const signal = this.run.signal;
    try {
      while (this.stepIndex < this.steps.length) {
        const step = this.steps[this.stepIndex];
        this.onProgress(step, this.stepIndex, this.steps.length);
        if (step.type === 'pair') {
          await playAudioEl(this.playerEl, this.chainUrlFn(step.pair), signal);
          playBeep();
          await waitForGap(speakingWindowMs(step.pair.end_ms - step.pair.start_ms, Number(localStorage.getItem("maatu.pace"))), signal);
          playEndTone();
        } else {
          await playAudioEl(this.playerEl, this.phraseUrlFn(step.phrase), signal);
        }
        this.stepIndex++;
      }
      this.onDone();
    } catch { if (!signal.aborted) this.onError(); }
  }
}
