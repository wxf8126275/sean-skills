// 由独立检查页驱动 iframe。预期来自已审核的蓝图，不读取原型内部的模型或路由函数。
const frame = document.createElement('iframe');
const doc = () => frame.contentDocument;
const win = () => frame.contentWindow;
const page = row => model.pages.find(p => p.id === row.page);
const route = key => model.routes.find(row => row.key === key);
function standalone(row) {
  while (row?.parent) row = route(row.parent);
  return row && page(row).kind === 'entry';
}
const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
const cases = new Set();
const behaviorCases = new Set();
const demoCases = new Set();
const presentations = new Set();
const journeyCases = new Set((model.journeys || []).flatMap(journey => journey.cases));
let journeyResults = [];
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const demo = el => el.closest('[data-case], [data-case-output], [data-demo], .case-demo');
let role, current;
const allowed = row => (row.roles || page(row).roles).includes(role);
function check(value, message) {
  if (!value) throw new Error([frame.width + 'px', role, current, message].join(' · '));
}
function layout() {
  for (const el of doc().querySelectorAll('html, body, main, nav, header, dialog, [data-route]')) {
    if (visible(el)) check(el.scrollWidth <= el.clientWidth + 1, el.tagName + ' 存在横向溢出');
  }
  const row = route(win().location.hash);
  if (standalone(row)) {
    check(![...doc().querySelectorAll('[data-main], #menu, #rail')].some(visible), '独立入口不应显示业务导航');
  } else if (row) {
    for (const link of doc().querySelectorAll('header a, nav a, [data-main] a, [data-entry] a')) {
      check(!visible(link) || !standalone(route(link.hash)), '业务导航混入独立入口 ' + link.hash);
    }
  }
  if (win().innerWidth > 400) return;
  const main = doc().querySelector('[data-main]');
  if (!visible(main)) return;
  const items = [...main.querySelectorAll('a')].filter(visible);
  let bar = main;
  while (bar && getComputedStyle(bar).position !== 'fixed') bar = bar.parentElement;
  const bottom = bar && Math.abs(bar.getBoundingClientRect().bottom - win().innerHeight) <= 1 &&
    bar.getBoundingClientRect().top > win().innerHeight / 2;
  for (const item of items) {
    const box = item.getBoundingClientRect();
    check(box.width >= 44 && box.height >= 44, '手机导航触控区域过小 ' + item.hash);
    if (bottom) check(Math.abs(box.top - items[0].getBoundingClientRect().top) <= 1 &&
      box.left >= 0 && box.right <= win().innerWidth && box.bottom <= win().innerHeight,
      '手机底部导航换行或超出视口 ' + item.hash);
  }
}
function click(el, label) {
  check(visible(el) && !el.disabled && getComputedStyle(el).pointerEvents !== 'none', '无法操作 ' + label);
  el.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
  const box = el.getBoundingClientRect();
  const left = Math.max(0, box.left), right = Math.min(win().innerWidth, box.right);
  const top = Math.max(0, box.top), bottom = Math.min(win().innerHeight, box.bottom);
  check(right > left && bottom > top, '控件不在可操作区域 ' + label);
  const hit = doc().elementFromPoint((left + right) / 2, (top + bottom) / 2);
  check(hit && el.contains(hit), '控件被遮挡 ' + label);
  el.click();
}
function view(row) {
  current = row.key;
  check(win().location.hash === row.key, '实际地址 ' + win().location.hash);
  const panel = doc().querySelector('[data-route="' + row.key + '"]');
  check(visible(panel), '缺少可见页面或 data-route');
  check(panel.innerText.includes(row.label), '未显示当前对象 ' + row.label);
  if (page(row).kind === 'modal') check(panel.closest('dialog[open], [role=dialog]'), '未打开弹窗');
  for (let parent = route(row.parent); parent; parent = route(parent.parent)) {
    const crumb = panel.querySelector('nav a[href="' + parent.key + '"]');
    check(visible(crumb) && crumb.innerText.includes(parent.label), '缺少上级对象 ' + parent.label);
  }
  for (const a of doc().querySelectorAll('a[href^="#"]')) {
    if (visible(a) && route(a.hash)) check(allowed(route(a.hash)), '出现越权入口 ' + a.hash);
  }
  layout();
  return panel;
}
function follow(link, row) {
  click(link, row.key);
  return view(row);
}
function menu(root, roots) {
  const toggle = doc().querySelector('#menu');
  if (visible(toggle) && toggle.getAttribute('aria-expanded') !== 'true') click(toggle, '展开菜单');
  const main = doc().querySelector('[data-main]');
  if (roots.length > 1 || visible(main)) {
    check(main, '缺少主导航 data-main');
    const actual = [...main.querySelectorAll('a')].filter(visible).map(a => a.hash).sort();
    const expected = roots.map(r => r.key).sort();
    check(JSON.stringify(actual) === JSON.stringify(expected), '主导航层级或角色错误 ' + actual);
    layout();
    follow(main.querySelector('a[href="' + root.key + '"]'), root);
  } else view(root);
}
async function until(test, message) {
  for (let index = 0; index < 60; index++) {
    if (test()) return;
    await pause(50);
  }
  check(false, message);
}
function elements(selector) {
  return [...doc().querySelectorAll(selector)].filter(el => !demo(el));
}
function control(selector) {
  const matches = elements(selector).filter(visible);
  check(matches.length === 1, '业务控件必须唯一且可见 ' + selector + '，实际 ' + matches.length);
  check(!matches[0].matches(':disabled') && !matches[0].closest('[inert], [aria-disabled="true"]'),
        '业务控件被禁用 ' + selector);
  return matches[0];
}
function observePresentation(c, el) {
  const row = route(win().location.hash);
  const dialog = el.closest('dialog[open], [role=dialog], [role=alertdialog]');
  const drawer = el.closest('[data-drawer]');
  for (const item of model.interactions.filter(i => i.cases.includes(c.id))) {
    if (item.page && item.page !== row?.page) continue;
    const kind = item.presentation;
    if ((kind === 'page' && !dialog && !drawer && el.closest('[data-route]')?.dataset.route === row?.key) ||
        (kind === 'drawer' && drawer) ||
        (['modal', 'confirm'].includes(kind) && dialog && !drawer) ||
        (kind === 'inline' && !dialog && !drawer)) {
      presentations.add(item.id);
    }
  }
}
function assertion(step) {
  if (step.hash !== undefined && win().location.hash !== step.hash) return false;
  if (!step.selector) return true;
  const matches = elements(step.selector);
  if (step.count !== undefined && matches.length !== step.count) return false;
  if (step.visible !== undefined && matches.some(visible) !== step.visible) return false;
  if (step.text !== undefined && !matches.filter(visible).some(el => {
    if (!el.innerText?.includes(step.text)) return false;
    const copy = el.cloneNode(true);
    copy.querySelectorAll('[data-case], [data-case-output], [data-demo], .case-demo').forEach(node => node.remove());
    return copy.textContent.includes(step.text);
  })) return false;
  if (step.value !== undefined && (matches.length !== 1 || matches[0].value !== step.value)) return false;
  if (step.checked !== undefined && (matches.length !== 1 || matches[0].checked !== step.checked)) return false;
  return true;
}
function storageSnapshot() {
  return [win().localStorage, win().sessionStorage].map(storage => ({...storage}));
}
function restoreStorage(snapshot) {
  [win().localStorage, win().sessionStorage].forEach((storage, index) => {
    storage.clear();
    for (const [key, value] of Object.entries(snapshot[index])) storage.setItem(key, value);
  });
}
function prepareActor(entry) {
  // 仅改变隔离环境的演示身份，地址、权限、操作结果仍从真实页面检查。
  const detail = {role, entry, applied:false};
  win().dispatchEvent(new (win().CustomEvent)('sean:role', {detail}));
  if (detail.applied) {
    check(![...doc().querySelectorAll('select[data-role]')].some(visible), '不应展示模拟角色下拉框');
    return;
  }
  // 兼容旧定制稿，不要求新原型创建下拉框。
  const picker = doc().querySelector('select[data-role]');
  if (model.roles.length > 1) {
    check(picker, '多角色原型未响应 sean:role');
    picker.value = role;
    picker.dispatchEvent(new (win().Event)('change', {bubbles:true}));
    check(doc().querySelector('select[data-role]')?.value === role, '角色切换失败');
  }
}
async function openBusinessRoute(key) {
  await loaded(() => { frame.src = '/preview/index.html?walk=' + Date.now() + key; });
  prepareActor(standalone(route(key)));
  if (win().location.hash !== key) win().location.hash = key;
  await until(() => win().location.hash === key && visible(doc().querySelector('[data-route="' + key + '"]')),
              '未能打开业务场景地址 ' + key);
  await pause(60);
}
async function businessCase(c, row, {preserve = false} = {}) {
  const snapshot = preserve ? null : storageSnapshot();
  try {
    await openBusinessRoute(c.walkthrough.start || row.key);
    for (const step of c.walkthrough.steps) {
      current = c.id + ' ' + step.action + ' ' + (step.selector || step.hash || '');
      if (['click', 'fill', 'select', 'check'].includes(step.action)) {
        await until(() => elements(step.selector).some(visible), '缺少业务控件 ' + step.selector);
        const el = control(step.selector);
        observePresentation(c, el);
        if (step.action === 'click') click(el, step.selector);
        if (step.action === 'fill') {
          check((el instanceof win().HTMLInputElement || el instanceof win().HTMLTextAreaElement) &&
                !el.readOnly && !['checkbox', 'radio', 'file', 'hidden'].includes(el.type), '不能填写 ' + step.selector);
          el.focus();
          el.value = step.value;
          el.dispatchEvent(new (win().Event)('input', {bubbles:true}));
        }
        if (step.action === 'select') {
          check(el instanceof win().HTMLSelectElement &&
                [...el.options].some(o => o.value === step.value && !o.disabled), '不存在可选项 ' + step.value);
          el.value = step.value;
          el.dispatchEvent(new (win().Event)('change', {bubbles:true}));
        }
        if (step.action === 'check') {
          check(['checkbox', 'radio'].includes(el.type), '不是选择控件 ' + step.selector);
          if (el.checked !== step.checked) click(el, step.selector);
          check(el.checked === step.checked, '选择状态未更新 ' + step.selector);
        }
        await pause(60);
      } else if (step.action === 'assert') {
        await until(() => assertion(step), '业务断言失败 ' + JSON.stringify(step));
      } else if (step.action === 'reload') {
        await loaded(() => win().location.reload());
        await pause(60);
      } else if (step.action === 'back' || step.action === 'forward') {
        win().history[step.action]();
        await pause(100);
      } else if (step.action === 'wait') {
        check(step.ms >= 0 && step.ms <= 5000, '等待时间超出范围');
        await pause(step.ms);
      }
      layout();
    }
    behaviorCases.add(c.id);
  } finally {
    if (!preserve) {
      // 普通场景隔离数据，业务旅程由外层在整条链路结束后统一恢复。
      restoreStorage(snapshot);
      await openBusinessRoute(row.key);
    }
  }
}
async function exercise(row) {
  for (const f of model.flows.filter(f => f.actor === role && f.page === row.page)) {
    for (const c of model.acceptance.filter(c => c.flow === f.id)) {
      if (cases.has(c.id)) continue;
      if (journeyCases.has(c.id)) continue;
      if (c.walkthrough) {
        await businessCase(c, row);
        cases.add(c.id);
        continue;
      }
      const panel = view(row);
      const button = panel.querySelector('[data-case="' + c.id + '"]');
      const before = panel.innerText;
      click(button, c.id);
      if (c.confirm) {
        check(doc().body.innerText.includes(c.confirm), c.id + ' 缺少确认提示');
        click(doc().querySelector('[data-cancel]'), '取消 ' + c.id);
        check(!visible(doc().querySelector('[data-confirm]')) && panel.innerText === before, c.id + ' 取消操作无效');
        click(button, c.id);
        click(doc().querySelector('[data-confirm]'), '确认 ' + c.id);
      }
      const results = [...panel.querySelectorAll('output')].filter(visible);
      check(results.some(el => el.dataset.state === (c.state || 'success') && el.innerText.includes(c.feedback || c.then)),
            c.id + ' 未显示预期的模拟反馈');
      cases.add(c.id);
      demoCases.add(c.id);
      layout();
    }
  }
}

function journeySummary(journey) {
  const actors = journey.cases.map(id => {
    const c = model.acceptance.find(item => item.id === id);
    return model.flows.find(flow => flow.id === c.flow).actor;
  });
  const roles = [...new Set(actors)];
  const names = Object.fromEntries(model.roles.map(item => [item.id, item.name]));
  const handoffs = actors.slice(1).flatMap((actor, index) => actor === actors[index] ? [] :
    [names[actors[index]] + ' → ' + names[actor]]);
  return {id:journey.id, name:journey.name, entities:journey.entities || [],
    cases:[...journey.cases], roles, handoffs};
}
async function runJourneys() {
  journeyResults = [];
  for (const journey of model.journeys || []) {
    const snapshot = storageSnapshot();
    const summary = journeySummary(journey);
    try {
      for (const caseId of journey.cases) {
        const c = model.acceptance.find(item => item.id === caseId);
        const flow = model.flows.find(item => item.id === c.flow);
        role = flow.actor;
        const row = route(c.walkthrough.start) ||
          model.routes.find(item => item.page === flow.page && item.roles.includes(role));
        check(row && allowed(row), '业务旅程无法访问场景入口 ' + caseId);
        await businessCase(c, row, {preserve:true});
        cases.add(c.id);
        behaviorCases.add(c.id);
      }
      journeyResults.push(summary);
    } finally {
      // 仅在整条链路结束后恢复数据，避免跨角色交接丢失前序写入。
      restoreStorage(snapshot);
    }
  }
}
function loaded(action) {
  return new Promise(resolve => { frame.onload = resolve; action(); });
}
async function historyStep(method, target) {
  await new Promise(resolve => {
    win().addEventListener('hashchange', resolve, {once: true});
    win().history[method]();
    setTimeout(resolve, 1000);
  });
  view(target);
}
async function explore(row) {
  view(row);
  await exercise(row);
  const children = model.routes.filter(r => r.parent === row.key && allowed(r));
  const shortcuts = row.links.map(link => route(link.key)).filter(allowed);
  for (const target of [...shortcuts, ...children]) {
    const entries = () => [...view(row).querySelectorAll('a[href="' + target.key + '"]')].filter(visible);
    if (target.parent === row.key && target.reveal && !entries().length) {
      const tab = control(target.reveal);
      check(view(row).contains(tab), '展开控件不在父页面 ' + target.reveal);
      click(tab, target.reveal);
      await until(() => entries().length, '展开后缺少入口 ' + target.key);
    }
    const anchors = entries();
    check(anchors.length === 1, '入口缺失或重复 ' + target.key);
    follow(anchors[0], target);
    if (frame.width === '1440' && (shortcuts.includes(target) || Object.keys(target.params).length || page(target).kind === 'step')) {
      await loaded(() => win().location.reload());
      view(target);
      await historyStep('back', row);
      await historyStep('forward', target);
    }
    if (shortcuts.includes(target)) {
      await historyStep('back', row);
    } else {
      await explore(target);
      const back = view(target).querySelector('a[href="' + row.key + '"]' + (page(target).kind === 'modal' ? '.back' : ''));
      follow(back, row);
    }
  }
}
async function run() {
  document.body.append(frame);
  for (const width of model.widths) {
    frame.width = String(width);
    frame.height = String(width === 320 ? 568 : width === 390 ? 844 : 920);
    await loaded(() => { frame.src = '/preview/index.html?width=' + width; });
    check(win().innerWidth === width, '窗口宽度不符');
    cases.clear();
    behaviorCases.clear();
    demoCases.clear();
    presentations.clear();
    journeyResults = [];
    for (const actor of model.roles) {
      role = actor.id;
      const roots = model.routes.filter(r => !r.parent && allowed(r));
      for (const root of roots.filter(standalone)) {
        current = root.key;
        await openBusinessRoute(root.key);
        await loaded(() => win().location.reload());
        await explore(root);
      }
      const business = roots.filter(r => !standalone(r));
      if (business.length) {
        // 无身份模拟的单角色原型也能从独立入口切回默认业务模块。
        if (standalone(route(win().location.hash))) await openBusinessRoute(business[0].key);
        else prepareActor(false);
      }
      for (const root of business) {
        menu(root, business);
        await explore(root);
      }
      const forbidden = model.routes.find(r => !allowed(r));
      if (forbidden) {
        await new Promise(resolve => {
          win().addEventListener('hashchange', resolve, {once:true});
          win().location.hash = forbidden.key;
        });
        check(!visible(doc().querySelector('[data-route="' + forbidden.key + '"]')) &&
              win().location.hash !== forbidden.key, '可直达无权查看的页面 ' + forbidden.key);
      }
    }
    await runJourneys();
    check(model.acceptance.every(c => cases.has(c.id)), '存在未覆盖的场景');
    for (const item of model.interactions) {
      check(presentations.has(item.id), item.id + ' 未在 ' + item.presentation + ' 中操作业务控件');
    }
  }
  return {widths:model.widths, roles:model.roles.map(r => r.id), cases:model.acceptance.map(c => c.id),
    behavior_cases:model.acceptance.filter(c => behaviorCases.has(c.id)).map(c => c.id),
    demo_cases:model.acceptance.filter(c => demoCases.has(c.id)).map(c => c.id), journeys:journeyResults};
}
run().catch(error => ({error: String(error)})).then(result => fetch('/result', {method:'POST', body:JSON.stringify(result)}));
