// 由独立检查页驱动 iframe。预期来自已审核的蓝图，不读取原型内部的模型或路由函数。
const frame = document.createElement('iframe');
frame.height = '920';
const doc = () => frame.contentDocument;
const win = () => frame.contentWindow;
const page = row => model.pages.find(p => p.id === row.page);
const route = key => model.routes.find(row => row.key === key);
const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
const cases = new Set();
let role, current;
const allowed = row => page(row).roles.includes(role);
function check(value, message) {
  if (!value) throw new Error([frame.width + 'px', role, current, message].join(' · '));
}
function layout() {
  for (const el of doc().querySelectorAll('html, body, main, nav, header, dialog, [data-route]')) {
    if (visible(el)) check(el.scrollWidth <= el.clientWidth + 1, el.tagName + ' 存在横向溢出');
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
  check(main, '缺少主导航 data-main');
  if (roots.length > 1 || visible(main)) {
    const actual = [...main.querySelectorAll('a')].filter(visible).map(a => a.hash).sort();
    const expected = roots.filter(r => page(r).kind === 'main').map(r => r.key).sort();
    check(JSON.stringify(actual) === JSON.stringify(expected), '主导航层级或角色错误 ' + actual);
    layout();
    follow(doc().querySelector('[data-main] a[href="' + root.key + '"], [data-entry] a[href="' + root.key + '"]'), root);
  } else view(root);
}
function exercise(row, panel) {
  for (const f of model.flows.filter(f => f.actor === role && f.page === row.page)) {
    for (const c of model.acceptance.filter(c => c.flow === f.id)) {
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
      layout();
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
  const panel = view(row);
  exercise(row, panel);
  const children = model.routes.filter(r => r.parent === row.key && allowed(r));
  const shortcuts = row.links.map(link => route(link.key)).filter(allowed);
  for (const target of [...shortcuts, ...children]) {
    const anchors = [...view(row).querySelectorAll('a[href="' + target.key + '"]')].filter(visible);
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
    await loaded(() => { frame.src = '/preview/index.html?width=' + width; });
    check(win().innerWidth === width, '窗口宽度不符');
    cases.clear();
    for (const actor of model.roles) {
      role = actor.id;
      const picker = doc().querySelector('[data-role]');
      if (model.roles.length > 1) {
        check(visible(picker), '缺少模拟角色切换');
        picker.value = role;
        picker.dispatchEvent(new Event('change', {bubbles:true}));
        check(picker.value === role, '角色切换失败');
      }
      const roots = model.routes.filter(r => !r.parent && allowed(r));
      for (const root of roots) {
        menu(root, roots);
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
    check(model.acceptance.every(c => cases.has(c.id)), '存在未覆盖的场景');
  }
  return {widths:model.widths, roles:model.roles.map(r => r.id), cases:model.acceptance.map(c => c.id)};
}
run().catch(error => ({error: String(error)})).then(result => fetch('/result', {method:'POST', body:JSON.stringify(result)}));
