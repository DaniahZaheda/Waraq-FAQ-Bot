const chat = document.querySelector('#chat');
const openButton = document.querySelector('#openChat');
const log = document.querySelector('#log');
const choices = document.querySelector('#choices');
const form = document.querySelector('form');
const input = document.querySelector('input');
const sender = 'web:' + crypto.randomUUID();

function bubble(text, mine=false) {
  const p = document.createElement('p');
  p.textContent = text;
  if (mine) p.className = 'me';
  log.append(p);
  log.scrollTop = log.scrollHeight;
}

function options(labels) {
  choices.replaceChildren();
  for (const label of labels) {
    const btn = document.createElement('button');
    btn.textContent = label;
    btn.onclick = () => send(label);
    choices.append(btn);
  }
}

async function send(text, reset=false) {
  if (!text || input.disabled) return;
  if (!reset) bubble(text, true);
  input.value = '';
  options([]);
  input.disabled = true;
  form.querySelector('button').disabled = true;
  document.querySelector('#clear').disabled = true;
  try {
    const response = await fetch('/whatsapp-webhook', {
      method: 'POST', body: new URLSearchParams({Body:text, From:sender}),
      signal: AbortSignal.timeout(20000)
    });
    if (!response.ok) throw Error();
    const xml = new DOMParser().parseFromString(await response.text(), 'application/xml');
    const answer = xml.querySelector('Message').textContent;
    if (reset) log.replaceChildren();
    bubble(answer);
    if (answer.includes('أي نوع')) options(['أبيض وأسود','ملون','مخططات A1','إلغاء']);
    else if (answer.includes('اسأليني') || answer.includes('ما لقيت'))
      options(['الدوام','الموقع','أسعار الطباعة']);
  } catch {
    bubble('تعذّر الاتصال. حاولي مرة ثانية.');
  } finally {
    input.disabled = false;
    form.querySelector('button').disabled = false;
    document.querySelector('#clear').disabled = false;
    if (!chat.hidden) input.focus();
  }
}

openButton.onclick = () => {
  chat.hidden = false;
  openButton.hidden = true;
  openButton.setAttribute('aria-expanded', 'true');
  if (!log.childElementCount) send('مرحبا', true);
  else input.focus();
};
document.querySelector('#closeChat').onclick = () => {
  chat.hidden = true;
  openButton.hidden = false;
  openButton.setAttribute('aria-expanded', 'false');
  openButton.focus();
};
document.querySelector('#clear').onclick = () => send('مسح', true);
form.onsubmit = event => {
  event.preventDefault();
  send(input.value.trim());
};
