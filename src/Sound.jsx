import { useEffect } from 'react';
import { follow, newName } from './stream.js';

// What the speakers of another node play, heard here: pieces of 20 ms, two channels, 48000 values a second.
// They are put one behind the other. If they come too late there is a gap; then the next ones wait a little longer,
// so that it does not happen again. Ref: https://www.w3.org/TR/webaudio-1.1/#AudioBufferSourceNode
const SIZE = 3840;
export default function Sound({ link, node, onState }) {
  useEffect(() => {
    const stop = new AbortController();
    const player = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' });
    let next = 0;
    let reserve = 0.06;
    onState('');
    (async () => {
      try {
        const stream = await follow(link, `/sound?node=${node}&by=${newName()}`, stop.signal);
        await player.resume();
        onState('on');
        for (;;) {
          const values = new Int16Array((await stream.bytes(SIZE)).buffer);
          const now = player.currentTime;
          if (next < now + 0.005) { if (next > now - 1) reserve = Math.min(0.3, reserve + 0.03); next = now + reserve; }
          if (next > now + reserve + 0.25) continue; // the clocks differ, or a lot came at once: catch up
          const piece = player.createBuffer(2, SIZE / 4, 48000);
          for (const side of [0, 1]) { const to = piece.getChannelData(side); for (let i = 0; i < to.length; i += 1) to[i] = values[2 * i + side] / 32768; }
          const source = player.createBufferSource();
          source.buffer = piece; source.connect(player.destination); source.start(next);
          next += piece.duration;
        }
      } catch (e) { if (!stop.signal.aborted) onState(e.message); }
    })();
    return () => { stop.abort(); player.close(); };
  }, [link, node]);
  return null;
}
