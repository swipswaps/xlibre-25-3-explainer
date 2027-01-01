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
// wait 30 ms longer, up to 0.3 s. How late the pictures are changes. The sound follows that by playing 3 % slower or quicker for a while, which hardly
// anybody hears. Until 31 Dec 2026 it jumped instead, and left out what did not fit: that was a hole each time.
// Ref: https://www.w3.org/TR/webaudio-1.1/#dom-audiobuffersourcenode-playbackrate
export function inTime() {
  let next = 0; // when the last piece ends, in seconds
  let reserve = 0.06;
  let quiet = true;
  const holes = [0, 0]; // how often, and the longest in ms
  return {
    holes,
    // A piece of LONG seconds is here NOW, and AIM is how late the pictures are. When does it begin, and how quickly does it play? Nothing: leave it out.
    // SILENT: nothing can be heard in it. The node leaves out longer silences, so what is missing after such a piece is no hole.
    plan(now, long, aim, silent) {
      let wait = Math.max(reserve, aim);
      let rate = 1;
      if (next < now + 0.005) {
        if (!quiet) {
          reserve = Math.min(0.3, reserve + 0.03);
          wait = Math.max(reserve, aim);
          holes[0] += 1; holes[1] = Math.max(holes[1], Math.round((now + wait - next) * 1000));
        }
        next = now + wait;
      } else if (next > now + wait + 0.6) return null; // much came at once after it had been held up
      else if (next > now + wait + 0.06) rate = 1.03;
      else if (next < now + wait - 0.06) rate = 0.97;
      quiet = silent;
      const at = next;
      next += long / rate;
      return { at, rate };
    },
  };
}

// Counts how often the picture stood still while something moved there, and why. A picture says when it was made (AT, the clock there), and for how many ms
// nothing had changed on that screen before (STILL). Then nobody could have shown more: a film that has no time to be unpacked stands still there as well.
// Else that computer made no picture for so long, or the picture was made in time and came late.
const WHY = ['nothing changed on the screen there either', 'that computer made no picture', 'the pictures came late'];
export const because = (whose) => { const some = WHY.map((words, i) => [whose[i], words]).filter(([n]) => n); return some.length === 1 ? `, because ${some[0][1]}` : some.length ? `: ${some.map(([n, words]) => `${n === 1 ? 'once' : `${n} times`} ${words}`).join(', ')}` : ''; };
export function stops(limit = 200) {
  let before = 0;
  let made = 0;
  let all = [];
  const sum = [0, 0]; // since the view was opened: how often, and the longest
  const whose = [0, 0, 0]; // how often for each reason
  return {
    sum,
    whose,
    shown(now, moves, at, still = 0) {
      const ms = Math.round(now - before);
      if (before && moves && ms > limit) {
        const why = still > ms * 0.6 ? 0 : at - made > ms * 0.6 ? 1 : 2;
        all.push([now, ms, why]); sum[0] += 1; sum[1] = Math.max(sum[1], ms); whose[why] += 1;
      }
      before = now;
      made = at;
      all = all.filter(([when]) => now - when < 60000);
    },
    inWords: () => (all.length ? ` In the last minute it stood still ${all.length === 1 ? 'once' : `${all.length} times`}, for ${Math.max(...all.map(([, ms]) => ms))} ms at most${because([0, 1, 2].map((n) => all.filter(([, , why]) => why === n).length))}.` : ''),
  };
}
