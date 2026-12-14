window.scenarios = {
  async A1({query, wait, check}) {
    await wait(() => query("#field-title"), "清单输入框未加载");
    query("#field-title").value = "准备周一的例会";
    query("#create-form button").click();
    await wait(() => query("#tbody tr"), "待办没有保存");
    check(query("#tbody td").textContent === "准备周一的例会", "事项内容不符");
    check(query("#tbody td:nth-child(2)").textContent === "否", "新事项应为未完成");
  },
  async A2({query, open, wait, check}) {
    query("#tbody .secondary").click();
    query("#tbody input[name=done]").click();
    query("#tbody button").click();
    await wait(() => query("#message").textContent === "已更新", "未保存完成状态");
    await open();
    await wait(() => query("#tbody tr"));
    check(query("#tbody td:nth-child(2)").textContent === "是", "刷新后完成状态丢失");
  },
  async A3({query, open, wait, check}) {
    query("#tbody").ownerDocument.defaultView.confirm = () => true;
    query("#tbody .danger").click();
    await wait(() => !query("#empty").hidden, "未能删除待办");
    await open();
    await wait(() => !query("#empty").hidden, "刷新后列表未清空");
    check(!query("#tbody tr"), "已删除的事项仍在列表内");
  },
};
