"use strict";

const byId = id => document.getElementById(id);
const form = byId("request");
const records = byId("records");
const message = byId("message");
let desk = false;
let generation = 0;
const today = new Date();
byId("visit-date").min = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

async function request(path, method = "GET", payload) {
  const response = await fetch("/api/booking" + path, {
    method,
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "操作失败，请重试");
  return data;
}

async function submit(action, button, notice) {
  button.disabled = true;
  message.textContent = "";
  try {
    await action();
    message.textContent = notice;
    await refresh();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function bookingRow(booking) {
  const row = byId("booking-row").content.firstElementChild.cloneNode(true);
  row.querySelector("strong").textContent = booking.pet_name;
  const time = row.querySelector("time");
  time.dateTime = booking.visit_date;
  time.textContent = booking.visit_date;
  const status = row.querySelector(".status");
  status.textContent = booking.confirmed ? "已确认" : "待确认";
  status.classList.toggle("confirmed", Boolean(booking.confirmed));
  if (desk && !booking.confirmed) {
    const button = document.createElement("button");
    button.textContent = "确认预约";
    button.onclick = () => submit(() => request("/" + booking.id, "PATCH", {confirmed: true}), button, "预约已确认");
    row.append(button);
  }
  return row;
}

async function refresh() {
  const token = ++generation;
  try {
    const {items} = await request("");
    if (token !== generation) return;
    byId("count").textContent = items.length;
    records.replaceChildren(...items.map(bookingRow));
    if (!items.length) records.textContent = desk ? "暂时没有要处理的预约" : "还没有预约。提交后，可在这里查看进度。";
  } catch (error) {
    if (token !== generation) return;
    const retry = document.createElement("button");
    retry.textContent = "重试";
    retry.onclick = refresh;
    records.replaceChildren("暂时无法加载预约。", retry);
  }
}

form.onsubmit = event => {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(form));
  submit(async () => {
    await request("", "POST", {...payload, confirmed: false});
    form.reset();
  }, form.querySelector("button"), "预约已提交，请等待门店确认。");
};

function switchView(showDesk) {
  desk = showDesk;
  form.hidden = desk;
  message.textContent = "";
  byId("owner").setAttribute("aria-pressed", String(!desk));
  byId("desk").setAttribute("aria-pressed", String(desk));
  byId("heading").textContent = desk ? "门店预约管理" : "预约到店护理";
  byId("summary").textContent = desk ? "核对宠物昵称和日期后，确认到店预约。" : "登记宠物护理预约，查看门店处理进度。";
  records.textContent = "正在加载…";
  refresh();
}

byId("owner").onclick = () => switchView(false);
byId("desk").onclick = () => switchView(true);
refresh();
