window.scenarios = {
  async A1({query, wait, check}) {
    await wait(() => query("#request button"), "预约页未加载");
    query("#pet-name").value = "豆包";
    query("#visit-date").value = "2032-06-18";
    query("#request button").click();
    await wait(() => query("#records .status"), "没有生成预约");
    check(query("#records").textContent.includes("豆包"), "宠物昵称不符");
    check(query("#records .status").textContent === "待确认", "首次提交应为待确认");
    check(!query("#records button"), "登记视图不应显示门店操作");
  },
  async A2({query, wait, check}) {
    query("#desk").click();
    await wait(() => query("#records button"), "门店看不到可处理预约");
    query("#records button").click();
    await wait(() => query("#records .status")?.textContent === "已确认", "处理结果未更新");
    check(!query("#records button"), "已确认预约仍能重复处理");
  },
  async A3({query, open, wait, check}) {
    await open();
    await wait(() => query("#records .status"), "刷新后预约丢失");
    check(query("#records .status").textContent === "已确认", "登记视图看不到已确认状态");
    check(query("#records time").dateTime === "2032-06-18", "日期未保存");
  },
};
