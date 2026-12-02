import workletUrl from './pcm-worklet.js?url';

export async function recordVoice() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } });
  let context;
  try {
    context = new AudioContext({ sampleRate: 16_000 });
    await context.resume();
    await context.audioWorklet.addModule(workletUrl);
    if (context.sampleRate !== 16_000) throw new Error('The microphone cannot record this audio format.');
    const recorder = new AudioWorkletNode(context, 'finvoice-recorder');
    const input = context.createMediaStreamSource(stream);
    const muted = context.createGain();
    muted.gain.value = 0;
    const chunks = [];
    recorder.port.onmessage = ({ data }) => chunks.push(new Uint8Array(data));
    input.connect(recorder).connect(muted).connect(context.destination);

    return async () => {
      stream.getTracks().forEach(track => track.stop());
      await context.close();
      const bytes = chunks.map(chunk => String.fromCharCode(...chunk)).join('');
      return btoa(bytes);
    };
  } catch (error) {
    stream.getTracks().forEach(track => track.stop());
    if (context) await context.close();
    throw error;
  }
}

export function replyAudioUrl(encoded) {
  const pcm = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
  const header = new DataView(new ArrayBuffer(44));
  const label = (offset, value) => [...value].forEach((char, i) => header.setUint8(offset + i, char.charCodeAt(0)));
  label(0, 'RIFF');
  header.setUint32(4, 36 + pcm.length, true);
  label(8, 'WAVEfmt ');
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, 24_000, true);
  header.setUint32(28, 48_000, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  label(36, 'data');
  header.setUint32(40, pcm.length, true);
  return URL.createObjectURL(new Blob([header.buffer, pcm], { type: 'audio/wav' }));
}
