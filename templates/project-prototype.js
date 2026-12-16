(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const model = JSON.parse($('#model').textContent);
  const pages = new Map(model.pages.map(p => [p.id, p]));
  const routes = new Map(model.routes.map(row => [row.key, row]));
  const pageOf = row => pages.get(row.page);
  let role = model.roles[0].id;
  const overlay = $('#overlay');
  const confirm = $('#confirm');
  const savedRole = 'sean-role-' + model.name;
  const allows = row => row && (row.roles || pageOf(row).roles).includes(role);
  const home = () => model.routes.find(row => allows(row) && !row.parent && pageOf(row).kind !== 'entry')
    || model.routes.find(row => allows(row) && !row.parent);

  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (className) el.className = className;
    return el;
  }
  function link(row, text, className) {
    const anchor = node('a', text, className);
    anchor.href = row.key;
    anchor.dataset.page = 'page-' + row.page;
    return anchor;
  }
  function chain(row) {
    const path = [];
    for (let at = row; at; at = routes.get(at.parent)) path.unshift(at);
    return path;
  }
  function setMenu(open) {
    $('#menu').setAttribute('aria-expanded', String(open));
    $('#rail').classList.toggle('open', open);
  }
  function navigation(row) {
    setMenu(false);
    const main = $('[data-main]');
    main.replaceChildren();
    const root = chain(row)[0];
    const standalone = root && pageOf(root).kind === 'entry';
    const items = standalone ? [] : model.routes.filter(r => !r.parent && allows(r) && pageOf(r).kind !== 'entry');
    for (const item of items) {
      const anchor = link(item, item.label);
      if (root === item) anchor.setAttribute('aria-current', 'page');
      main.append(anchor);
    }
    const shell = $('#shell');
    shell.classList.toggle('standalone', Boolean(standalone));
    shell.classList.toggle('single', items.length < 2);
    // 窄屏只将能放进一行的短标题放到底部，长标题或更多模块使用折叠菜单。
    shell.classList.toggle('compact', items.length >= 2 && items.length <= 5 &&
      items.every(item => Array.from(item.label).length * 13 + 8 <= 300 / items.length));
  }
  function destinations(row, panel) {
    const page = pageOf(row);
    const grid = node('div', '', 'cards');
    for (const shortcut of row.links) {
      const target = routes.get(shortcut.key);
      if (!allows(target)) continue;
      const card = link(target, shortcut.label, 'card shortcut');
      card.append(node('small', chain(target).slice(1).map(r => r.label).join(' / ') || target.label));
      grid.append(card);
    }
    for (const next of model.routes.filter(r => r.parent === row.key && allows(r))) {
      const child = pageOf(next);
      const card = link(next, child.param ? next.label : child.action || child.name, 'card');
      card.append(node('small', next.summary || child.purpose));
      grid.append(card);
    }
    if (grid.childElementCount) panel.append(grid);
    else if (model.pages.some(p => p.parent === page.id && p.roles.includes(role))) {
      panel.append(node('p', '暂无记录', 'empty'));
    }
  }
  function ask(message, callback) {
    $('#confirm p').textContent = message;
    $('[data-cancel]').onclick = () => confirm.close();
    $('[data-confirm]').onclick = () => { confirm.close(); callback(); };
    confirm.showModal();
  }
  function activity(flow) {
    const box = node('article');
    box.dataset.demo = 'true';
    box.append(node('h2', flow.name));
    for (const operation of model.interactions.filter(item => item.flow === flow.id)) {
      const spec = node('aside', '', 'empty');
      spec.append(node('strong', operation.label + ' · ' + operation.presentation),
        node('p', operation.reason), node('p', '取消与离开 ' + operation.cancel),
        node('p', '待定制实际业务控件，真实操作走查通过后再提审。'));
      box.append(spec);
    }
    const entity = model.entities.find(e => e.name === flow.entity) ||
      (!flow.entity && model.entities.length === 1 && !model.pages[0].kind ? model.entities[0] : null);
    const fields = node('div', '', 'fields');
    for (const field of entity?.fields || []) {
      const label = node('label', field.label);
      const input = node('input');
      input.name = field.name;
      input.type = ({boolean: 'checkbox', integer: 'number', number: 'number', date: 'date'})[field.type] || 'text';
      const sample = flow.example?.[field.name] || '';
      if (input.type === 'checkbox') input.checked = sample === 'true';
      else input.value = sample;
      label.append(input);
      fields.append(label);
    }
    if (fields.childElementCount) box.append(fields);
    const actions = node('div', '', 'actions');
    const result = node('output');
    result.setAttribute('aria-live', 'polite');
    for (const scenario of model.acceptance.filter(c => c.flow === flow.id)) {
      if (scenario.walkthrough) continue;
      const button = node('button', '场景演示 · ' + (scenario.action || scenario.when));
      button.dataset.case = scenario.id;
      button.dataset.result = scenario.then;
      button.title = scenario.given;
      const apply = () => {
        const state = scenario.state || 'success';
        result.dataset.state = state;
        const messages = {loading: '加载中', error: '操作失败', empty: '暂无数据', success: '操作完成'};
        result.replaceChildren(node('strong', messages[state]), node('p', scenario.feedback || scenario.then));
        const values = Array.from(fields.querySelectorAll('input:not([type=checkbox])'), input => input.value);
        if (state === 'success' && values.some(Boolean)) result.append(node('small', values.filter(Boolean).join(' · ')));
      };
      button.onclick = () => scenario.confirm ? ask(scenario.confirm, apply) : apply();
      actions.append(button);
    }
    box.append(actions, result);
    return box;
  }
  function screen(row) {
    const panel = node('section');
    panel.id = 'page-' + row.page;
    panel.dataset.route = row.key;
    const page = pageOf(row);
    const trail = node('nav', '', 'trail');
    trail.setAttribute('aria-label', '面包屑');
    for (const ancestor of chain(row).slice(0, -1)) trail.append(link(ancestor, ancestor.label));
    if (row.parent) {
      trail.append(node('span', row.label));
      panel.append(trail);
    }
    const banner = node('div', '', 'banner');
    const intro = node('div');
    if (page.param) intro.append(node('small', page.name));
    intro.append(node('h1', row.label), node('p', row.summary || page.purpose));
    banner.append(intro);
    if (row.parent) {
      const back = link(routes.get(row.parent), page.kind === 'modal' ? '关闭' : '返回上级', 'back');
      banner.append(back);
    }
    panel.append(banner);
    destinations(row, panel);
    for (const flow of model.flows.filter(f => f.page === row.page && f.actor === role)) {
      panel.append(activity(flow));
    }
    return panel;
  }
  function render() {
    confirm.close();
    overlay.close();
    overlay.replaceChildren();
    const requested = routes.get(location.hash);
    const row = allows(requested) ? requested : home();
    const denied = location.hash && !allows(requested);
    if (row?.key !== location.hash) history.replaceState(null, '', row?.key || '#');
    navigation(row);
    const main = $('main');
    main.replaceChildren();
    if (!row) return main.append(node('p', '当前角色暂无可用入口'));
    if (denied) main.append(node('p', '此页面不可用，请检查角色或对象。', 'empty'));
    if (pageOf(row).kind === 'modal') {
      main.append(screen(routes.get(row.parent)));
      overlay.append(screen(row));
      overlay.oncancel = event => { event.preventDefault(); go(row.parent); };
      overlay.showModal();
    } else main.append(screen(row));
    window.scrollTo(0, 0);
  }
  function go(key) {
    if (key !== location.hash) history.pushState(null, '', key);
    render();
  }
  try {
    const last = sessionStorage.getItem(savedRole);
    if (model.roles.some(r => r.id === last)) role = last;
  } catch { /* 本地文件可能禁用存储 */ }
  // 仅供离线原型走查，产品界面不提供角色切换控件。
  window.addEventListener('sean:role', ({detail}) => {
    if (!model.roles.some(r => r.id === detail?.role)) return;
    role = detail.role;
    try { sessionStorage.setItem(savedRole, role); } catch { /* 只保留本页 */ }
    const start = detail.entry && model.routes.find(r => !r.parent && allows(r) && pageOf(r).kind === 'entry');
    history.replaceState(null, '', (start || home())?.key || '#');
    render();
    detail.applied = true;
  });
  $('#menu').onclick = () => setMenu($('#menu').getAttribute('aria-expanded') === 'false');
  document.addEventListener('click', event => {
    const anchor = event.target.closest('a[data-page]');
    if (!anchor || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(anchor.hash);
  });
  window.addEventListener('hashchange', render);
  render();
})();
