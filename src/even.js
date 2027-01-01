// Shows pictures as evenly as they were made. A Wi-Fi holds everything up for a moment now and then; whoever shows each picture as soon as
// it comes shows that too. So each one is shown a little later than it could be, always by the same time: as long as the latest of the last ones
// was late, and a quarter more, but 0.7 s at most. That is what every video call does with its sound. While you use mouse and keyboard there, nothing is held back.
// Ref: https://datatracker.ietf.org/doc/html/rfc3550 (section 6.4.1, interarrival jitter) and https://www.w3.org/TR/webcodecs/#videoframe-interface
export const MOST = 700; // ms
export const lag = { ms: 0 }; // how much later the pictures are shown now, so that the sound can wait for them
// Something moves from the moment that 4 pictures came within a second until 1.5 s pass with fewer than 2. Until 31 Dec 2026 it took 10 in a second, and no
// more than that kept it so. A slow computer sends about 10, so it went to and fro all the time: the pictures jumped, and the sound with them.
// When it begins, the first ones are shown a third slower until they are as late as the others. So nothing stands still for that.
export function evenly() {
  let moves = false;
  let used = 0; // how much later they are shown now: HOLD, except in the beginning
  let trips = []; // when a picture was ready here, and how long after it was made, by two clocks that differ
  let hold = 40;
  let old = -1; // HOLD of the last picture, if it was that late
  let before = 0;
  let last = 0;
  return {
    // A picture that was made at AT (the clock there) is ready NOW (the clock here). When to show it?
    plan(at, now, atOnce) {
      trips = trips.filter(([when]) => now - when < 10000);
      trips.push([now, now - at]);
      const all = trips.map(([, trip]) => trip);
      const least = Math.min(...all);
      const lately = trips.filter(([when]) => now - when < 1500);
      moves = moves ? lately.length >= 2 : lately.filter(([when]) => now - when < 1000).length >= 4;
      hold = Math.min(MOST, Math.max((Math.max(...all) - least) * 1.25, hold - Math.max(0, now - before) / 100)); // after 10 s without a late one it shrinks, by 10 ms in a second
      const there = used === old;
      used = atOnce || !moves ? 0 : there ? hold : Math.min(hold, used + Math.max(0, now - before) / 3);
      old = used === hold ? hold : -1;
      before = now;
      last = used ? Math.max(last, now, at + least + used) : now;
      lag.ms = used;
      return last;
    },
  };
}

// When to play each piece of sound: one right behind the other, about as late as the pictures are. If the pieces are too late, there is a hole, and from then on they
// wait 30 ms longer, up to 0.3 s. How late the pictures are changes, and the sound follows. Until 31 Dec 2026 it jumped: that was a hole each time. Then it played
// 3 % slower or quicker for a while. But that changes each tone by half a semitone, for single pieces of 20 ms, up to 50 times a second: it warbled. Now it
// leaves out or repeats whole waves, which keeps every tone as it is, as the sound of video calls does: TURN 1 or -1, or 2 and -2 if there is much to do. See fit().
// It may be 120 ms too late or 60 ms too early before anything is done, since most people notice 125 and 45 ms.
// Ref: https://www.itu.int/rec/R-REC-BT.1359 (when sound and picture seem apart)
// Ref: https://webrtc.googlesource.com/src/+/refs/heads/main/modules/audio_coding/neteq/ (accelerate.cc, preemptive_expand.cc)
const A_SECOND = 48000;
export function inTime() {
  let next = 0; // when the last piece ends, in values: a whole number, or the browser would mix neighbouring values to get in between
  let reserve = 0.06;
  let quiet = true;
  let turn = 0;
  const holes = [0, 0]; // how often, and the longest in ms
  return {
    holes,
    // A piece is here NOW, and AIM is how late the pictures are. When does it begin, and should it become shorter or longer? Nothing: leave it out.
    // SILENT: nothing can be heard in it. The node leaves out longer silences, so what is missing after such a piece is no hole.
    plan(now, aim, silent) {
      let wait = Math.max(reserve, aim);
      if (next < (now + 0.005) * A_SECOND) {
        if (!quiet) {
          reserve = Math.min(0.3, reserve + 0.03);
          wait = Math.max(reserve, Math.min(aim, 0.25)); // a hole is heard, and that it is early is not for long: longer pieces make up for it
          holes[0] += 1; holes[1] = Math.max(holes[1], Math.round((now + wait) * 1000 - next / 48));
        }
        next = Math.ceil((now + wait) * A_SECOND);
      }
      const late = next / A_SECOND - now - wait;
      if (late > 1.2) return null; // much came at once after it had been held up
      if (late > 0.12) turn = 1; else if (late < -0.06) turn = -1; else if (turn > 0 ? late < 0.02 : late > -0.02) turn = 0;
      quiet = silent;
      if (silent && turn > 0) return null; // nobody hears that this one is missing
      if (silent && turn < 0) next += A_SECOND / 50; // nor that it is there twice
      return { at: next / A_SECOND, turn: Math.abs(late) > 0.4 ? turn * 2 : turn };
    },
    // So many values does it have in the end.
    took(size) { next += size; },
  };
}

// Makes a piece of sound shorter (TURN 1) or longer (-1) by one wave or a few, 2.5 to 10 ms, and mixes one into the other. Only where the sound repeats itself so well that
// nobody hears it. Else the piece stays as it is, and the next one is tried, with a little less demand each time. SIDES: left and right. One of 6 pieces at most, or of 3 if there is much to do.
export function fit() {
  let demand = 0.97;
  let since = 6;
  const alike = (x, lag, from, step) => {
    let [both, one, two] = [0, 1e-9, 1e-9];
    for (let i = from; i + lag < x.length; i += step) { both += x[i] * x[i + lag]; one += x[i] * x[i]; two += x[i + lag] * x[i + lag]; }
    return both / Math.sqrt(one * two);
  };
  return (sides, want) => {
    since += 1;
    if (!want || since < 6 / Math.abs(want)) return sides;
    const turn = Math.sign(want);
    const size = sides[0].length;
    const mono = sides[0].map((v, i) => v + sides[1][i]);
    const thin = new Float32Array(size >> 2).map((_, i) => mono[4 * i] + mono[4 * i + 1] + mono[4 * i + 2] + mono[4 * i + 3]);
    let [lag, best] = [0, -1];
    for (let l = 30; l <= size >> 3; l += 1) { const a = alike(thin, l, 0, 1); if (a > best) [lag, best] = [l, a]; }
    const near = lag * 4;
    best = -1;
    for (let l = near - 4; l <= Math.min(near + 4, size >> 1); l += 1) { const a = alike(mono, l, 0, 1); if (a > best) [lag, best] = [l, a]; }
    if (best < demand) { demand = Math.max(0, demand - 0.005); return sides; }
    demand = 0.97; since = 0;
    const mixed = size - lag;
    return sides.map((x) => new Float32Array(size - turn * lag).map((_, i) => {
      if (turn > 0) { const part = (i + 0.5) / mixed; return x[i] * (1 - part) + x[i + lag] * part; }
      if (i < lag) return x[i];
      if (i >= size) return x[i - lag];
      const part = (i - lag + 0.5) / mixed;
      return x[i] * (1 - part) + x[i - lag] * part;
    }));
  };
}

// Counts how often the picture stood still while something moved there, and why. A picture says when it was made (AT, the clock there), and for how many ms
// nothing had changed on that screen before (STILL). Then nobody could have shown more: a film that has no time to be unpacked stands still there as well.
// Else that computer made no picture for so long, or the picture was made in time and came late. STUCK: for how many ms this browser itself had no time.
const WHY = ['nothing changed on the screen there either', 'that computer made no picture', 'the pictures came late', 'this browser had no time'];
export const because = (whose) => { const some = WHY.map((words, i) => [whose[i], words]).filter(([n]) => n); return some.length === 1 ? `, because ${some[0][1]}` : some.length ? `: ${some.map(([n, words]) => `${n === 1 ? 'once' : `${n} times`} ${words}`).join(', ')}` : ''; };
export function stops(limit = 200) {
  let before = 0;
  let made = 0;
  let all = [];
  const sum = [0, 0]; // since the view was opened: how often, and the longest
  const whose = [0, 0, 0, 0]; // how often for each reason
  return {
    sum,
    whose,
    shown(now, moves, at, still = 0, stuck = 0) {
      const ms = Math.round(now - before);
      if (before && moves && ms > limit) {
        const why = still > ms * 0.6 ? 0 : at - made > ms * 0.6 ? 1 : stuck > ms * 0.6 ? 3 : 2;
        all.push([now, ms, why]); sum[0] += 1; sum[1] = Math.max(sum[1], ms); whose[why] += 1;
      }
      before = now;
      made = at;
      all = all.filter(([when]) => now - when < 60000);
    },
    inWords: () => (all.length ? ` In the last minute it stood still ${all.length === 1 ? 'once' : `${all.length} times`}, for ${Math.max(...all.map(([, ms]) => ms))} ms at most${because([0, 1, 2, 3].map((n) => all.filter(([, , why]) => why === n).length))}.` : ''),
  };
}
