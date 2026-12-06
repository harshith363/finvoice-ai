import workletUrl from './pcm-worklet.js?url';

export function startVoiceSession(settings, onEvent, onMicLevel) {
  let context;
  let stream;
  let socket;
  let ready = false;
  let stopped = false;
  let draftRevision = 0;
  let pendingDraft;
  let tradeInstrument = settings.trade_instrument ?? null;
  let nextPlaybackTime = 0;
  const playing = new Set();
  const startupTimeout = window.setTimeout(() => {
    fail('Voice took too long to connect. Try again or use the form.');
  }, 20_000);

  function interrupt() {
    for (const source of playing) source.stop();
    playing.clear();
    nextPlaybackTime = 0;
  }

  function stop() {
    if (stopped) return;
    stopped = true;
    window.clearTimeout(startupTimeout);
    interrupt();
    stream?.getTracks().forEach(track => track.stop());
    socket?.close();
    context?.close().catch(() => {});
  }

  function fail(message) {
    if (stopped) return;
    stop();
    onEvent({ type: 'closed', message });
  }

  function flushDraft() {
    if (!stopped && ready && pendingDraft && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(pendingDraft));
      pendingDraft = undefined;
    }
  }

  function play(audio) {
    if (!audio.byteLength || audio.byteLength % 2) return;
    const pcm = new DataView(audio);
    const buffer = context.createBuffer(1, pcm.byteLength / 2, 24_000);
    const samples = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) samples[i] = pcm.getInt16(i * 2, true) / 32768;
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.onended = () => playing.delete(source);
    const now = context.currentTime;
    const start = nextPlaybackTime > now ? nextPlaybackTime : now + 0.04;
    source.start(start);
    playing.add(source);
    nextPlaybackTime = start + buffer.duration;
  }

  async function connect() {
    if (stopped) return;
    const unavailable = 'Microphone unavailable. Check permissions or enter the details manually.';
    try {
      context = new AudioContext({ sampleRate: 16_000 });
      await context.resume();
      if (stopped) return;
      if (context.sampleRate !== 16_000) {
        fail('The microphone cannot record this audio format.');
        return;
      }
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
      if (stopped) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      await context.audioWorklet.addModule(workletUrl);
      if (stopped) return;
      const recorder = new AudioWorkletNode(context, 'finvoice-recorder');
      const input = context.createMediaStreamSource(stream);
      const muted = context.createGain();
      muted.gain.value = 0;
      recorder.port.onmessage = ({ data }) => {
        if (stopped || !ready || socket.readyState !== WebSocket.OPEN) return;
        if (socket.bufferedAmount > 32_000) {
          fail('The voice connection slowed down. Try again or use the form.');
          return;
        }
        const samples = new Int16Array(data);
        let sumOfSquares = 0;
        for (const sample of samples) sumOfSquares += (sample / 32768) ** 2;
        onMicLevel?.(Math.sqrt(sumOfSquares / samples.length));
        socket.send(data);
      };
      stream.getAudioTracks().forEach(track => {
        track.addEventListener('ended', () => fail(unavailable));
      });
      input.connect(recorder).connect(muted).connect(context.destination);

      const url = new URL('/api/voice/live', window.location.href);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(url);
      socket.binaryType = 'arraybuffer';
      socket.onopen = () => { if (!stopped) socket.send(JSON.stringify(settings)); };
      socket.onclose = event => fail(event.reason || 'Voice disconnected. Try again or use the form.');
      socket.onmessage = ({ data }) => {
        if (stopped) return;
        if (typeof data !== 'string') {
          if (!playing.size) onEvent({ type: 'speaking' });
          play(data);
          return;
        }
        const event = JSON.parse(data);
        if (event.type === 'ready') {
          ready = true;
          window.clearTimeout(startupTimeout);
          flushDraft();
        }
        if (event.draft_revision !== undefined && event.draft_revision !== draftRevision) return;
        if (event.type === 'interrupted') interrupt();
        onEvent(event);
      };
    } catch {
      fail(unavailable);
    }
  }

  // Defer setup so the caller has installed its cleanup handler before events fire.
  queueMicrotask(connect);
  return {
    stop,
    updateDraft(draft, instrument = tradeInstrument) {
      tradeInstrument = instrument;
      pendingDraft = { type: 'draft', revision: ++draftRevision, draft, trade_instrument: tradeInstrument };
      flushDraft();
    },
    notifyTrade(id) {
      if (ready && !stopped && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'trade_recorded', id }));
      }
    },
  };
}
