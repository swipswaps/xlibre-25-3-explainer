// Shows pictures as evenly as they were made. A Wi-Fi holds everything up for a moment now and then; whoever shows each picture as soon as
// it comes shows that too. So each one is shown a little later than it could be, always by the same time: as long as the latest of the last ones
// was late, and a quarter more, but 0.7 s at most. That is what every video call does with its sound. While you use mouse and keyboard there, nothing is held back.
// Ref: https://datatracker.ietf.org/doc/html/rfc3550 (section 6.4.1, interarrival jitter) and https://www.w3.org/TR/webcodecs/#videoframe-interface
export const MOST = 700; // ms
export const lag = { ms: 0 }; // how much later the pictures are shown now, so that the sound can wait for them
export function evenly() {
  let trips = []; // when a picture was ready here, and how long after it was made, by two clocks that differ
  let hold = 40;
  let before = 0;
  let last = 0;
  return {
    // A picture that was made at AT (the clock there) is ready NOW (the clock here). When to show it?
    plan(at, now, atOnce) {
      trips = trips.filter(([when]) => now - when < 10000);
      trips.push([now, now - at]);
      const all = trips.map(([, trip]) => trip);
      const least = Math.min(...all);
      hold = Math.min(MOST, Math.max((Math.max(...all) - least) * 1.25, hold - Math.max(0, now - before) / 100)); // after 10 s without a late one it shrinks, by 10 ms in a second
      before = now;
      const moves = trips.filter(([when]) => now - when < 1000).length >= 10; // a film or a scroll; a single change shows at once
      last = atOnce || !moves ? now : Math.max(last, now, at + least + hold);
      lag.ms = atOnce || !moves ? 0 : hold;
      return last;
    },
  };
}

// Counts how often the picture stood still although the screen there went on changing.
export function stops(limit = 200) {
  let before = 0;
  let all = [];
  const sum = [0, 0]; // since the view was opened: how often, and the longest
  return {
    sum,
    shown(now, moves) {
      const ms = Math.round(now - before);
      if (before && moves && ms > limit) { all.push([now, ms]); sum[0] += 1; sum[1] = Math.max(sum[1], ms); }
      before = now;
      all = all.filter(([when]) => now - when < 60000);
    },
    inWords: () => (all.length ? ` In the last minute it stood still ${all.length === 1 ? 'once' : `${all.length} times`}, for ${Math.max(...all.map(([, ms]) => ms))} ms at most.` : ''),
  };
}
