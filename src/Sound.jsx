import { useEffect } from 'react';
import { fit, inTime, lag } from './even.js';
import { follow, newName } from './stream.js';

// What the speakers of another node play, heard here: pieces of 20 ms, two channels, 48000 values a second. They come packed with Opus
// if this browser can unpack that (0.1 instead of 1.5 Mbit/s), each with its length in two bytes ahead of it. They are put one behind
// the other. When the pictures wait, the sound waits about as long: more than 80 ms ahead of the lips would be noticed. When to play each one: even.js.
// Ref: https://www.w3.org/TR/webcodecs/#audiodecoder-interface and https://www.w3.org/TR/webaudio-1.1/#AudioBufferSourceNode
const SIZE = 3840;
const OPUS = { codec: 'opus', sampleRate: 48000, numberOfChannels: 2 };
const canUnpack = async () => { try { return (await AudioDecoder.isConfigSupported(OPUS)).supported === true; } catch { return false; } };

export default function Sound({ link, node, ask, onState }) {
  useEffect(() => {
    const stop = new AbortController();
    const player = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' });
    const by = newName();
    const when = inTime();
    const fitted = fit();
    let unpack = null;
    onState('');
    const play = (size, fill) => {
      const came = [0, 1].map((side) => { const values = new Float32Array(size); fill(values, side); return values; });
      const how = when.plan(player.currentTime, lag.ms / 1000, !came.some((side) => side.some((v) => Math.abs(v) > 0.0005)));
      if (!how) return;
      const sides = fitted(came, how.turn);
      when.took(sides[0].length);
      const piece = player.createBuffer(2, sides[0].length, 48000);
      sides.forEach((values, side) => piece.copyToChannel(values, side));
      const source = player.createBufferSource();
      source.buffer = piece; source.connect(player.destination); source.start(how.at);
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
          if (long && n % 10 === 0) ask(link, '/do', { do: 'input', by, seen: n, holes: when.holes, events: [] }).catch(() => {}); // so that no more than a second is ever on its way
          if (packed) unpack.decode(new EncodedAudioChunk({ type: 'key', timestamp: n * 20000, data }));
          else { const values = new Int16Array(data.buffer); play(SIZE / 4, (to, side) => { for (let i = 0; i < to.length; i += 1) to[i] = values[2 * i + side] / 32768; }); }
        }
      } catch (e) { if (!stop.signal.aborted) onState(e.message); }
    })();
    return () => { stop.abort(); if (unpack && unpack.state !== 'closed') unpack.close(); player.close(); };
  }, [link, node]);
  return null;
}
