"use strict";

const state = { entities: [], active: null };

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch (_) { data = null; }
  }
  if (!res.ok) {
    throw new Error((data && data.error) || `请求失败 (${res.status})`);
  }
  return data;
}

function showMessage(text, isError = false) {
  const box = $("message");
  box.textContent = text;
  box.hidden = !text;
  box.className = isError ? "message error" : "message ok";
}

function currentEntity() {
  return state.entities.find((entity) => entity.name === state.active);
}

function labelOf(field) {
  return field.label || field.name;
}

function makeInput(field) {
  const input = document.createElement("input");
  input.name = field.name;
  input.id = `field-${field.name}`;
  input.required = field.type !== "boolean" && field.required;
  if (field.type === "boolean") {
    input.type = "checkbox";
  } else if (field.type === "date") {
    input.type = "date";
  } else if (field.type === "integer" || field.type === "number") {
    input.type = "number";
    input.step = field.type === "integer" ? "1" : "any";
  } else {
    input.type = "text";
    input.maxLength = 2000;
  }
  return input;
}

function collectPayload(entity, elements) {
  const payload = {};
  for (const field of entity.fields) {
    const input = elements[field.name];
    if (field.type === "boolean") {
      payload[field.name] = input.checked;
    } else if (input.value !== "") {
      payload[field.name] = field.type === "integer"
        ? Number.parseInt(input.value, 10)
        : field.type === "number" ? Number.parseFloat(input.value) : input.value;
    }
  }
  return payload;
}

function renderForm() {
  const entity = currentEntity();
  const form = $("create-form");
  form.innerHTML = "";
  $("form-title").textContent = `新增${entity.label}`;

  for (const field of entity.fields) {
    const row = document.createElement("label");
    row.className = "field";
    const caption = document.createElement("span");
    caption.textContent = labelOf(field) + (field.required && field.type !== "boolean" ? " *" : "");
    row.appendChild(caption);
    row.appendChild(makeInput(field));
    form.appendChild(row);
  }

  const submit = document.createElement("button");
  submit.type = "submit";
  submit.textContent = "提交";
  form.appendChild(submit);
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      await api(`/api/${entity.name}`, {
        method: "POST",
        body: JSON.stringify(collectPayload(entity, form.elements)),
      });
      HTMLFormElement.prototype.reset.call(form);
      showMessage("已保存");
      await loadItems();
    } catch (error) {
      showMessage(error.message, true);
    }
  };
}

function display(field, value) {
  if (value === null || value === undefined) return "";
  if (field.type === "boolean") return value ? "是" : "否";
  return String(value);
}

function editRow(row, item) {
  const entity = currentEntity();
  row.innerHTML = "";
  const elements = {};
  for (const field of entity.fields) {
    const cell = document.createElement("td");
    const input = makeInput(field);
    if (field.type === "boolean") {
      input.checked = Boolean(item[field.name]);
    } else {
      input.value = item[field.name] ?? "";
    }
    cell.appendChild(input);
    elements[field.name] = input;
    row.appendChild(cell);
  }

  const created = document.createElement("td");
  created.textContent = item.created_at || "";
  row.appendChild(created);

  const actions = document.createElement("td");
  const save = document.createElement("button");
  save.type = "button";
  save.textContent = "保存";
  save.onclick = async () => {
    try {
      await api(`/api/${entity.name}/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify(collectPayload(entity, elements)),
      });
      showMessage("已更新");
      await loadItems();
    } catch (error) {
      showMessage(error.message, true);
    }
  };
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "secondary";
  cancel.textContent = "取消";
  cancel.onclick = () => loadItems();
  actions.append(save, cancel);
  row.appendChild(actions);
}

function buildRow(item) {
  const entity = currentEntity();
  const row = document.createElement("tr");
  for (const field of entity.fields) {
    const cell = document.createElement("td");
    cell.textContent = display(field, item[field.name]);
    row.appendChild(cell);
  }
  const created = document.createElement("td");
  created.textContent = item.created_at || "";
  row.appendChild(created);

  const actions = document.createElement("td");
  const edit = document.createElement("button");
  edit.type = "button";
  edit.className = "secondary";
  edit.textContent = "编辑";
  edit.onclick = () => editRow(row, item);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "danger";
  remove.textContent = "删除";
  remove.onclick = async () => {
    if (!window.confirm("确认删除这条记录？")) return;
    try {
      await api(`/api/${entity.name}/${item.id}`, { method: "DELETE" });
      showMessage("已删除");
      await loadItems();
    } catch (error) {
      showMessage(error.message, true);
    }
  };
  actions.append(edit, remove);
  row.appendChild(actions);
  return row;
}

function renderTable(items) {
  const entity = currentEntity();
  const thead = $("thead");
  const tbody = $("tbody");
  thead.innerHTML = "";
  tbody.innerHTML = "";

  const headRow = document.createElement("tr");
  for (const field of entity.fields) {
    const th = document.createElement("th");
    th.textContent = labelOf(field);
    headRow.appendChild(th);
  }
  for (const caption of ["创建时间", "操作"]) {
    const th = document.createElement("th");
    th.textContent = caption;
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);

  for (const item of items) {
    tbody.appendChild(buildRow(item));
  }

  $("empty").hidden = items.length > 0;
}

async function loadItems() {
  const entity = currentEntity();
  const data = await api(`/api/${entity.name}`);
  if (entity === currentEntity()) renderTable(data.items);
}

function renderTabs() {
  const nav = $("tabs");
  nav.innerHTML = "";
  for (const entity of state.entities) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = entity.label;
    button.className = entity.name === state.active ? "tab active" : "tab";
    button.onclick = () => {
      state.active = entity.name;
      render();
    };
    nav.appendChild(button);
  }
}

async function render() {
  renderTabs();
  renderForm();
  try {
    await loadItems();
  } catch (error) {
    showMessage(error.message, true);
  }
}

async function boot() {
  try {
    const data = await api("/api/meta");
    state.entities = data.entities;
    if (!state.entities.length) {
      showMessage("没有实体定义：检查 app/entities.json", true);
      return;
    }
    state.active = state.entities[0].name;
    await render();
  } catch (error) {
    showMessage(error.message, true);
  }
}

boot();
