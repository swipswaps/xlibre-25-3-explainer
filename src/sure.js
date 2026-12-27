// A question with Yes and No, inside the page. Browsers silently answer No to window.confirm in a page that is shown
// inside another site, as Own.jsx does. Ref: https://developer.mozilla.org/en-US/docs/Web/API/Window/confirm
export const sure = (text) => new Promise((ok) => {
  const box = document.createElement('dialog');
  const say = document.createElement('p');
  say.textContent = text;
  const row = document.createElement('form');
  row.method = 'dialog'; row.className = 'row';
  for (const [value, label] of [['', 'No'], ['yes', 'Yes']]) {
    const button = document.createElement('button');
    button.value = value; button.textContent = label;
    row.append(button);
  }
  box.append(say, row);
  box.addEventListener('close', () => { ok(box.returnValue === 'yes'); box.remove(); });
  document.body.append(box);
  box.showModal();
});
