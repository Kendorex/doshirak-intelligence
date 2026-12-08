'use strict';
const $ = id => document.getElementById(id);
const rub = kopecks => kopecks == null ? '—' : new Intl.NumberFormat('ru-RU', {style:'currency',currency:'RUB',maximumFractionDigits:kopecks % 100 ? 2 : 0}).format(kopecks / 100);
const dateLabel = value => new Date(value + 'T12:00:00').toLocaleDateString('ru-RU', {day:'numeric',month:'long'});
let state = null, busy = false, dirty = false;

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text != null) el.textContent = text;
  return el;
}
function notice(id, text) { $(id).textContent = text; $(id).hidden = !text; }
async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch { throw new Error('Сервер вернул неизвестный ответ. Проверьте, запущено ли приложение.'); }
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : 'Проверьте введённые значения: суммы должны быть неотрицательными, не более двух знаков после запятой.';
    throw new Error(detail);
  }
  return data;
}
function setBusy(value, menu = false) {
  busy = value;
  for (const el of document.querySelectorAll('button, #statement-file')) el.disabled = value;
  $('agent-progress').hidden = !value;
  $('progress-text').textContent = menu ? 'Агент подбирает продукты и проверяет цены. Это может занять несколько минут…' : 'Агент изучает данные и вызывает нужные инструменты…';
  $('create-menu').textContent = value && menu ? 'Подбираем продукты…' : 'Составить меню';
}
function safeProductLink(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && parsed.hostname === 'vkusvill.ru' ? parsed.href : null;
  } catch { return null; }
}
function richText(container, text) {
  // Text is always inserted as text nodes; generated HTML is never trusted.
  const parts = text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\(https:\/\/[^\s)]+\))/g);
  for (const part of parts) {
    if (part.startsWith('**') && part.endsWith('**')) container.append(node('strong', '', part.slice(2,-2)));
    else {
      const link = part.match(/^\[([^\]]+)\]\((.+)\)$/);
      const url = link && safeProductLink(link[2]);
      if (url) { const a = node('a','',link[1]); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; container.append(a); }
      else container.append(document.createTextNode(part));
    }
  }
}
function addMessage(role, text, tools = []) {
  $('chat-empty').hidden = true;
  const el = node('article', `message ${role}`);
  el.append(node('span','speaker',role === 'user' ? 'Ты' : 'Доширак'));
  const body = node('div', 'message-body'); richText(body,text); el.append(body);
  if (tools.length) el.append(node('div','tool-note','Проверено через инструменты: ' + tools.join(' · ')));
  $('messages').append(el);
  $('messages').scrollTop = $('messages').scrollHeight;
}
function render(data, resetHistory = false) {
  state = data;
  const f = data.finance;
  $('balance').value = data.settings.balance == null ? '' : data.settings.balance / 100;
  $('scholarship').value = data.settings.scholarship / 100;
  $('reserve').value = (data.settings.reserve || 0) / 100;
  $('payday-amount').textContent = rub(data.settings.scholarship);
  if (f) {
    $('payday-date').textContent = dateLabel(f.next_scholarship);
    $('days-left').textContent = `${f.days_left} ${f.days_left % 10 === 1 && f.days_left % 100 !== 11 ? 'день' : [2,3,4].includes(f.days_left % 10) && ![12,13,14].includes(f.days_left % 100) ? 'дня' : 'дней'}`;
    $('probability').replaceChildren(document.createTextNode(f.probability == null ? '—' : String(f.probability).replace('.',',')), node('span','',f.probability == null ? '' : '%'));
    $('probability-caption').textContent = f.balance == null ? 'сначала введи остаток' : f.probability == null ? 'недостаточно истории' : 'при привычных тратах';
    $('daily-limit').textContent = rub(f.daily_limit);
    $('food-budget').textContent = rub(f.food_budget);
    const tag = $('forecast-tag');
    tag.className = 'tag';
    if (f.balance == null) tag.textContent = 'Нужен остаток';
    else if (f.probability == null) {tag.textContent = 'Мало истории';tag.classList.add('warning');}
    else if (f.probability >= 75) tag.textContent = 'Есть запас';
    else if (f.probability >= 40) {tag.textContent = 'Нужен план';tag.classList.add('warning');}
    else {tag.textContent = 'Пора экономить';tag.classList.add('danger');}
    let text = f.balance == null ? 'Введи остаток слева — проверим, хватит ли его до 25-го.' : f.average_daily == null ? 'Загрузите выписку с историей расходов для прогноза.' : `Обычно уходит ${rub(f.average_daily)} в день.`;
    if (f.balance != null && f.shortfall > 0) text += ` При таком темпе до выплаты не хватит около ${rub(f.shortfall)}.`;
    if (f.balance != null && f.shortfall === 0) text += ' По среднему расходу денег хватает; отдельные дорогие покупки могут изменить прогноз.';
    if (f.stale_days > 7) text += ` Выписка не обновлялась ${f.stale_days} дн. — прогноз менее надёжен.`;
    $('forecast-note').textContent = text;
    $('method-text').textContent = f.method;
    $('statement-name').textContent = f.statement.filename;
    $('statement-info').textContent = `${f.statement.rows} операций · CSV / Excel`;
    $('history-period').textContent = f.history_start ? `${dateLabel(f.history_start)} — ${dateLabel(f.history_end)}` : 'Нет завершённых дней для анализа';
    $('history-footnote').textContent = `Без доходов и переводов. ${f.history_days} дней истории, включая дни без покупок.` + (f.statement.skipped ? ` Пропущено строк: ${f.statement.skipped}.` : '') + (f.statement.future_rows ? ` Будущие операции исключены: ${f.statement.future_rows}.` : '');
    $('categories').replaceChildren();
    const total = f.categories.reduce((sum,c) => sum + c.amount,0);
    for (const c of f.categories.slice(0,5)) {
      const block = node('div','category');
      const row = node('div','category-row'); row.append(node('span','',c.name),node('strong','',rub(c.amount)));
      const track = node('div','category-track'), fill = node('div','category-fill');
      // Width set via a CSS custom property; no raw category values enter CSS.
      fill.style.setProperty('--ratio', total ? c.amount / total : 0); track.append(fill); block.append(row,track); $('categories').append(block);
    }
  } else {
    $('statement-name').textContent = 'Загрузите выписку CSV или XLSX';
    $('statement-info').textContent = 'Файл из истории операций Т-Банка, до 8 МБ.';
  }
  const connected = data.integrations.llm_configured;
  $('llm-status').textContent = connected ? data.integrations.model : 'Нужен API-ключ';
  $('llm-status').className = 'tag' + (connected ? '' : ' warning');
  notice('connection-notice', connected ? '' : (data.integrations.configuration_error || 'Настройте API в .env и перезапустите приложение.') + ' Расчёт по выписке уже работает.');
  if (resetHistory) {
    $('messages').replaceChildren($('chat-empty'));
    $('chat-empty').hidden = data.history.length > 0;
    for (const m of data.history) addMessage(m.role,m.content);
  }
  renderMenu(data.menu);
}
function renderMenu(menu) {
  const container = $('menu-content'); container.replaceChildren();
  container.hidden = !menu; $('menu-empty').hidden = !!menu;
  if (!menu) return;
  const summary = node('div','menu-summary'); summary.append(node('strong','',`Корзина: ${rub(menu.total)}`),node('span','',`Из бюджета ${rub(menu.budget)}`));container.append(summary);
  container.append(node('p','menu-explanation',menu.explanation));
  container.append(node('h3','basket-title','Что купить'));
  const basket = node('ul','basket');
  for (const p of menu.basket) {
    const li = node('li'), info = node('div'); const url = safeProductLink(p.url);
    if (url) {const a = node('a','',p.name); a.href=url; a.target='_blank'; a.rel='noopener noreferrer';info.append(a);}
    else info.append(node('span','',p.name));
    const saleUnit = p.unit === 'кг' || p.unit === 'kg' ? 'кг' : 'ед.';
    info.append(node('small','',`${p.quantity} ${saleUnit} × ${rub(p.price)}${p.size ? ' · '+p.size+' за единицу' : ''}${p.promo ? ' · '+p.promo : ''}${p.min_quantity > 1 ? ' · акция от '+p.min_quantity+' ед.' : ''}${p.price_note ? ' · '+p.price_note : ''}`));
    if(p.grams_per_day)info.append(node('small','',`В среднем ${p.grams_per_day} г в день · упаковки округлены вверх`));
    li.append(info,node('strong','',rub(p.subtotal))); basket.append(li);
  }
  container.append(basket);
  const days = node('div','day-list');
  menu.days.forEach((day,index) => {
    const detail = node('details','day'); if (!index) detail.open=true;
    detail.append(node('summary','',`День ${day.day}`));
    const meals = node('dl','day-meals');
    for (const [label,key] of [['Завтрак','breakfast'],['Обед','lunch'],['Ужин','dinner']]) meals.append(node('dt','',label),node('dd','',day[key]));
    detail.append(meals); days.append(detail);
  });
  container.append(days);
  const checked = new Date(menu.checked_at).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});
  container.append(node('p','menu-source',`Проверено ${checked}. ${menu.source_scope || menu.address} Меню до ${dateLabel(menu.next_scholarship)}. Учитывайте условия акций.`));
}

$('settings-form').addEventListener('input', () => {dirty=true; $('settings-status').textContent='Есть изменения. Нажмите «Рассчитать бюджет».';});
$('settings-form').addEventListener('submit',async e => {
  e.preventDefault(); if(busy) return;
  notice('global-error',''); $('save-settings').disabled=true;
  try {
    const payload={balance:$('balance').value,scholarship:$('scholarship').value,reserve:$('reserve').value || '0'};
    render(await api('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}));
    dirty=false; $('settings-status').textContent='Бюджет пересчитан.';
  } catch(err){notice('global-error',err.message);} finally{$('save-settings').disabled=false;}
});
$('statement-file').addEventListener('change',async e => {
  const file=e.target.files[0]; if(!file || busy) return;
  if(file.size>8*1024*1024){notice('global-error','Файл слишком большой. Максимум — 8 МБ.');e.target.value='';return;}
  notice('global-error','');const form=new FormData();form.append('file',file);
  $('upload-label').textContent='Импорт…';
  try {render(await api('/api/statement',{method:'POST',body:form}),true);dirty=false;}
  catch(err){notice('global-error',err.message);}finally{$('upload-label').textContent='Заменить';e.target.value='';}
});
$('upload-label').addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();if(!busy)$('statement-file').click();}});
async function sendMessage(message) {
  if(busy || !message.trim())return;
  if(dirty){notice('chat-error','Сначала сохраните изменения кнопкой «Рассчитать бюджет».');return;}
  notice('chat-error',''); addMessage('user',message);$('message').value='';$('message').style.height='auto';setBusy(true);
  try {const response=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message})});addMessage('assistant',response.reply,response.tools);}
  catch(err){notice('chat-error',err.message);$('message').value=message;}
  finally{setBusy(false);$('message').focus();}
}
$('chat-form').addEventListener('submit',e=>{e.preventDefault();sendMessage($('message').value.trim());});
$('message').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('chat-form').requestSubmit();}});
$('message').addEventListener('input',e=>{e.target.style.height='auto';e.target.style.height=Math.min(e.target.scrollHeight,150)+'px';});
for(const button of document.querySelectorAll('[data-prompt]'))button.addEventListener('click',()=>sendMessage(button.dataset.prompt));
$('create-menu').addEventListener('click',async()=>{
  if(busy)return;
  if(dirty){notice('menu-error','Сначала сохраните изменения кнопкой «Рассчитать бюджет».');return;}
  notice('menu-error','');setBusy(true,true);
  try {const response=await api('/api/menu',{method:'POST'});state.menu=response.menu;renderMenu(response.menu);}
  catch(err){notice('menu-error',err.message);}finally{setBusy(false);}
});
api('/api/dashboard').then(data=>render(data,true)).catch(err=>notice('global-error',err.message));
