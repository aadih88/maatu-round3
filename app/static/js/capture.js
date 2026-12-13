// One microphone owner. A cancelled permission prompt may still resolve later.
let captureEpoch = 0;
let activeTake = null;
const comparisonUrls = new Set();

function cancelCapture() {
  captureEpoch++;
  activeTake?.cancel();
}
function discardComparisons() {
  cancelCapture();
  for (const url of comparisonUrls) URL.revokeObjectURL(url);
  comparisonUrls.clear();
}
window.addEventListener('pagehide', discardComparisons);
document.addEventListener('visibilitychange', () => { if (document.hidden && activeTake) cancelCapture(); });

async function startTake(onFinish, onMeter) {
  cancelCapture();
  const epoch = captureEpoch;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error('Microphone recording is unavailable in this browser.');
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const release = () => stream.getTracks().forEach(track => track.stop());
  if (epoch !== captureEpoch) { release(); throw Error('Capture cancelled.'); }
  try {
    const mimeType = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus'].find(t => MediaRecorder.isTypeSupported(t));
    if (!mimeType) throw Error('Choose a browser with WebM or Ogg recording support.');
    const recorder = new MediaRecorder(stream, { mimeType });
    const chunks = [];
    let cancelled = false, finished = false, timer, meterTimer, context;
    if (onMeter && window.AudioContext) {
      try {
        context=new AudioContext();
        const analyser=context.createAnalyser();
        context.createMediaStreamSource(stream).connect(analyser);
        analyser.fftSize=256;
        const buffer=new Uint8Array(analyser.fftSize);
        meterTimer=setInterval(()=>{
          analyser.getByteTimeDomainData(buffer);
          onMeter(Math.max(...buffer.map(v=>Math.abs(v-128)))/128);
        },100);
      } catch { context?.close(); context=null; }
    }
    const finish = () => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);clearInterval(meterTimer);context?.close();
      release();
      if (activeTake === take) activeTake = null;
      onFinish(cancelled || epoch !== captureEpoch || !chunks.some(chunk => chunk.size) ? null : new Blob(chunks, {type: mimeType}));
    };
    const stop = () => { if (recorder.state !== 'inactive') recorder.stop(); };
    const take = { stop, pause(){recorder.pause();},resume(){recorder.resume();},cancel() { cancelled = true; stop(); finish(); } };
    recorder.ondataavailable = e => chunks.push(e.data);
    recorder.onstop = finish;
    recorder.onerror = take.cancel;
    stream.getAudioTracks()[0].onended = take.cancel;
    recorder.start(200);
    activeTake = take;
    timer = setTimeout(stop, 55000);
    return take;
  } catch (error) { release(); throw error; }
}

function wireComparison(button, area) {
  const label = button.innerHTML;
  let take, url;
  button.onclick = async () => {
    if (take) { take.stop(); return; }
    button.disabled = true;
    if (url) { URL.revokeObjectURL(url); comparisonUrls.delete(url); }
    area.textContent = 'Waiting for microphone permission…';
    try {
      take = await startTake(blob => {
        take = null;
        button.innerHTML = label;
        area.textContent = blob ? 'Listen to your attempt.' : 'Capture cancelled.';
        if (!blob) return;
        const audio = document.createElement('audio');
        url = URL.createObjectURL(blob);
        comparisonUrls.add(url);
        audio.src = url;
        area.append(audio);
        enhanceAudio(audio, {variant: 'compact'});
      });
      area.textContent = 'Recording on this device.';
      button.textContent = 'Stop';
    } catch { area.textContent = 'Microphone unavailable. You can still practise aloud.'; }
    finally { button.disabled = false; }
  };
}
