// An answer of the helper that goes on and on, read piece by piece. Ref: https://streams.spec.whatwg.org/
export async function follow(link, path, signal) {
  const res = await fetch(`http://127.0.0.1:${link.port}${path}`, { headers: { Authorization: `Bearer ${link.key}` }, signal });
  if (!res.ok) throw new Error((await res.json()).error);
  const from = res.body.getReader();
  let parts = [];
  let have = 0;
  const more = async () => {
    const { done, value } = await from.read();
    if (done) throw new Error('The connection to that node ended.');
    parts.push(value); have += value.length;
  };
  const take = (size) => {
    const out = new Uint8Array(size);
    let at = 0;
    while (at < size) {
      const part = parts[0].subarray(0, size - at);
      out.set(part, at); at += part.length;
      if (part.length === parts[0].length) parts.shift(); else parts[0] = parts[0].subarray(part.length);
    }
    have -= size;
    return out;
  };
  const bytes = async (size) => { while (have < size) await more(); return take(size); };
  const line = async () => {
    for (;;) {
      let before = 0;
      for (const part of parts) {
        const at = part.indexOf(10);
        if (at >= 0) return JSON.parse(new TextDecoder().decode(take(before + at + 1)));
        before += part.length;
      }
      await more();
    }
  };
  return { bytes, line, type: res.headers.get('content-type') || '' };
}
export const newName = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (n) => n.toString(16).padStart(2, '0')).join('');
