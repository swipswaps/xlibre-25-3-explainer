import { useEffect } from 'react';
import { lag } from './even.js';
import { follow, newName } from './stream.js';

// What the speakers of another node play, heard here: pieces of 20 ms, two channels, 48000 values a second. They come packed with Opus
// if this browser can unpack that (0.1 instead of 1.5 Mbit/s), each with its length in two bytes ahead of it. They are put one behind
// the other. If they come too late there is a gap; then the next ones wait a little longer, so that it does not happen again. When the
// pictures wait (even.js), the sound waits as long: more than 80 ms ahead of the lips would be noticed.
// Ref: https://www.w3.org/TR/webcodecs/#audiodecoder-interface and https://www.w3.org/TR/webaudio-1.1/#AudioBufferSourceNode
const SIZE = 3840;
const OPUS = { codec: 'opus', sampleRate: 48000, numberOfChannels: 2 };
const canUnpack = async () => { try { return (await AudioDecoder.isConfigSupported(OPUS)).supported === true; } catch { return false; } };

export default function Sound({ link, node, ask, onState }) {
  useEffect(() => {
    const stop = new AbortController();
    const player = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' });
    const by = newName();
    let next = 0;
    let reserve = 0.06;
    let unpack = null;
    onState('');
    const play = (size, fill) => {
      const now = player.currentTime;
      const wait = Math.max(reserve, lag.ms / 1000);
      if (next < now + 0.005) { if (next > now - 1) reserve = Math.min(0.3, reserve + 0.03); next = now + wait; } else if (next < now + lag.ms / 1000 - 0.08) next = now + wait;
      if (next > now + wait + 0.25) return; // the clocks differ, or a lot came at once: catch up
      const piece = player.createBuffer(2, size, 48000);
      for (const side of [0, 1]) fill(piece.getChannelData(side), side);
      const source = player.createBufferSource();
      source.buffer = piece; source.connect(player.destination); source.start(next);
      next += piece.duration;
    };
    (async () => {
      try {
        const can = await canUnpack();
        const stream = await follow(link, `/sound?node=${node}&by=${by}&as=${can ? 'opus' : 'raw'}`, stop.signal);
        const packed = stream.type.startsWith('audio/opus');
        const long = packed || stream.type.startsWith('audio/L16'); // else a helper from before this version, without lengths
        if (packed) {
          unpack = new AudioDecoder({ output: (data) => { play(data.numberOfFrames, (to, side) => data.copyTo(to, { planeIndex: side, format: 'f32-planar' })); data.close(); }, error: (e) => { if (!stop.signal.aborted) onState(e.message); stop.abort(); } });
          unpack.configure(OPUS);
        }
        await player.resume();
        onState(packed ? 'on' : `the sound comes without being packed and takes 1.5 Mbit/s, because ${can ? 'the library libopus is missing there' : 'this browser cannot unpack Opus'}. On a slow way that delays the picture`);
        for (let n = 1; ; n += 1) {
          const [a, b] = long ? await stream.bytes(2) : [SIZE >> 8, SIZE & 255];
          const data = await stream.bytes(a * 256 + b);
          if (long && n % 10 === 0) ask(link, '/do', { do: 'input', by, seen: n, events: [] }).catch(() => {}); // so that no more than a second is ever on its way
          if (packed) unpack.decode(new EncodedAudioChunk({ type: 'key', timestamp: n * 20000, data }));
          else { const values = new Int16Array(data.buffer); play(SIZE / 4, (to, side) => { for (let i = 0; i < to.length; i += 1) to[i] = values[2 * i + side] / 32768; }); }
        }
      } catch (e) { if (!stop.signal.aborted) onState(e.message); }
    })();
    return () => { stop.abort(); if (unpack && unpack.state !== 'closed') unpack.close(); player.close(); };
  }, [link, node]);
  return null;
}
