#!/usr/bin/env python3
"""生成公众号配图：HTML -> Chrome headless screenshot (2x)。

数据全部来自 git 历史（见 build_data.txt），不手填。
用法: python3 gen_figs.py
"""
import os
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(ROOT, "assets")
os.makedirs(ASSETS, exist_ok=True)

FONT = '"Noto Sans CJK SC","Noto Sans SC","Source Han Sans SC",sans-serif'

BASE = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{margin:0;padding:0}
body{width:1080px;font-family:%s;color:#16202E;background:#FAF9F6;-webkit-font-smoothing:antialiased;}
.stage{width:1080px;position:relative;overflow:hidden;background:#FAF9F6;}
.kicker{font-size:15px;letter-spacing:2.6px;font-weight:700;color:#E5533D;text-transform:uppercase;}
h1{margin:0;font-weight:900;letter-spacing:-0.5px;}
.sub{color:#5B6577;}
.mono{font-family:"DejaVu Sans Mono","Noto Sans CJK SC",monospace;}
""" % FONT


def shot(name, body, height, dark=False):
    bg = "#0E1420" if dark else "#FAF9F6"
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>{BASE}
.stage{{height:{height}px;background:{bg}}}
</style></head><body><div class="stage">{body}</div></body></html>"""
    html_path = os.path.join(ROOT, f"_{name}.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(doc)
    png = os.path.join(ASSETS, f"{name}.png")
    subprocess.run(
        ["google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", "--force-device-scale-factor=2",
         f"--window-size=1080,{height}", f"--screenshot={png}",
         f"file://{html_path}"],
        check=True, capture_output=True,
    )
    size = os.path.getsize(png)
    print(f"{name}.png  {height}x1080 @2x  {size//1024} KB")


# ---------------------------------------------------------------- 封面
cover = """
<div style="position:absolute;inset:0;padding:64px 72px;color:#EDF1F8;">
  <div style="display:flex;justify-content:space-between;align-items:baseline;">
    <div class="kicker" style="color:#FF6B52;">SEAN &nbsp;/&nbsp; AI-NATIVE TEAM WORKFLOW</div>
    <div class="mono" style="font-size:15px;color:#7C879C;">v5.0.1</div>
  </div>

  <div style="margin-top:66px;">
    <div style="font-size:60px;font-weight:900;line-height:1.28;letter-spacing:-1px;">
      我给 AI 写了本<br>交接手册，<br>
      <span style="color:#FF6B52;">然后用 35 天学会删掉它</span>
    </div>
    <div style="margin-top:34px;width:96px;height:4px;background:#FF6B52;"></div>
    <div style="margin-top:28px;font-size:22px;line-height:1.9;color:#9BA7BC;">
      一个技能从 330 行涨到 1297 行，再被一刀砍到 135 行。<br>
      这不是压缩，是换了一个问题。
    </div>
  </div>

  <div style="position:absolute;left:72px;bottom:56px;display:flex;gap:56px;">
    <div><div class="mono" style="font-size:30px;font-weight:700;color:#EDF1F8;">35 天</div>
         <div style="font-size:14px;color:#6F7B90;margin-top:6px;">330 行 → 135 行</div></div>
    <div><div class="mono" style="font-size:30px;font-weight:700;color:#EDF1F8;">25 次</div>
         <div style="font-size:14px;color:#6F7B90;margin-top:6px;">提交</div></div>
    <div><div class="mono" style="font-size:30px;font-weight:700;color:#EDF1F8;">13 份</div>
         <div style="font-size:14px;color:#6F7B90;margin-top:6px;">按需加载的文档</div></div>
  </div>

  <div style="position:absolute;right:-40px;top:200px;width:300px;height:300px;
              border:1px solid #232C3D;border-radius:50%;"></div>
  <div style="position:absolute;right:40px;top:300px;width:180px;height:180px;
              border:1px solid #1B2434;border-radius:50%;"></div>
</div>
"""
shot("00-cover", cover, 740, dark=True)


# ---------------------------------------------------------------- 图1 断片
fig1 = """
<div style="padding:52px 56px;">
  <div class="kicker">问题</div>
  <h1 style="font-size:41px;line-height:1.35;margin-top:14px;">
    换个人接手，第一句话总是<br>
    <span style="color:#E5533D;">「这个功能怎么做的？文件在哪？」</span>
  </h1>

  <div style="display:flex;gap:28px;margin-top:38px;">

    <div style="flex:1;background:#FDF1EE;border:1px solid #F3CFC7;border-radius:16px;padding:26px 24px;">
      <div style="font-size:14px;font-weight:800;letter-spacing:1.5px;color:#C0392B;">没有交接</div>
      <div style="margin-top:18px;background:#fff;border:1px solid #EFD6D0;border-radius:10px;padding:14px 16px;">
        <div style="font-size:16px;font-weight:700;">AI A · 做完一半</div>
        <div style="font-size:13px;color:#8A929E;margin-top:4px;">会话结束 / 上下文清空 / 换了模型</div>
      </div>
      <div style="text-align:center;color:#C0392B;font-size:20px;line-height:1.6;margin:6px 0;">┆<br>✕<br>┆</div>
      <div style="background:#fff;border:1px solid #EFD6D0;border-radius:10px;padding:14px 16px;">
        <div style="font-size:16px;font-weight:700;">AI B · 从零开始</div>
        <div style="margin-top:10px;display:flex;flex-direction:column;gap:7px;">
          <div style="font-size:13.5px;background:#FDF1EE;border-radius:6px;padding:6px 10px;">文件在哪？</div>
          <div style="font-size:13.5px;background:#FDF1EE;border-radius:6px;padding:6px 10px;">改到哪一步了？</div>
          <div style="font-size:13.5px;background:#FDF1EE;border-radius:6px;padding:6px 10px;">测试怎么跑？</div>
        </div>
      </div>
      <div style="margin-top:18px;font-size:14px;color:#C0392B;font-weight:700;">
        → 重新考古，然后重写一遍已经写过的代码
      </div>
    </div>

    <div style="flex:1;background:#EDF5F0;border:1px solid #C9E1D2;border-radius:16px;padding:26px 24px;">
      <div style="font-size:14px;font-weight:800;letter-spacing:1.5px;color:#1E7A4D;">有 handoff.md</div>
      <div style="margin-top:18px;background:#fff;border:1px solid #D7E6DC;border-radius:10px;padding:14px 16px;">
        <div style="font-size:16px;font-weight:700;">AI A · 做完一个 task</div>
        <div style="font-size:13px;color:#8A929E;margin-top:4px;">顺手写 15 行交接</div>
      </div>
      <div style="text-align:center;color:#1E7A4D;font-size:18px;margin:4px 0;">↓</div>
      <div style="background:#FFFDF3;border:1px solid #E8DFB8;border-radius:10px;padding:14px 16px;">
        <div class="mono" style="font-size:13px;color:#8A7A2E;">docs/test-reports/…/handoff.md</div>
        <div style="margin-top:9px;font-size:13.5px;line-height:1.85;color:#3A4250;">
          做了什么 · 改了哪些文件<br>
          下一步是谁 · 怎么验证<br>
          卡在哪 · 哪些坑已经踩过
        </div>
      </div>
      <div style="text-align:center;color:#1E7A4D;font-size:18px;margin:4px 0;">↓</div>
      <div style="background:#fff;border:1px solid #D7E6DC;border-radius:10px;padding:14px 16px;">
        <div style="font-size:16px;font-weight:700;">AI B · 读完直接开工</div>
        <div style="font-size:13px;color:#8A929E;margin-top:4px;">不问一句，不返工</div>
      </div>
    </div>

  </div>
</div>
"""
shot("01-break", fig1, 700)


# ---------------------------------------------------------------- 图2 体积演进
vals = [330, 619, 783, 939, 1098, 1253, 1286, 1297, 187, 188, 133, 135]
PLOT_H = 380
MAXV = 1300
cols = []
for i, v in enumerate(vals):
    h = int(v / MAXV * PLOT_H)
    if i < 7:
        cls, color = "bar", "#C9D2E0"
    elif i == 7:
        cls, color = "bar", "#E5533D"
    else:
        cls, color = "bar", "#2F6FED"
    label = ""
    if i == 0:
        label = '<div class="val">330</div>'
    elif i == 7:
        label = '<div class="val" style="color:#E5533D;font-weight:800;">1297</div>'
    elif i == 11:
        label = '<div class="val" style="color:#2F6FED;font-weight:800;">135</div>'
    else:
        label = '<div class="val">&nbsp;</div>'
    cols.append(f"""
      <div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;">
        <div style="height:30px;display:flex;align-items:flex-end;font-size:15px;color:#8A929E;">{label}</div>
        <div style="width:46px;height:{h}px;background:{color};border-radius:3px 3px 0 0;"></div>
        <div class="mono" style="height:26px;line-height:26px;font-size:12px;color:#98A1AE;">#{i+1}</div>
      </div>""")

fig2 = f"""
<div style="padding:48px 56px;">
  <div class="kicker">数据</div>
  <h1 style="font-size:40px;line-height:1.35;margin-top:12px;">同一份技能，33 天里的两种长度</h1>
  <div style="font-size:16px;color:#5B6577;margin-top:10px;">纵轴：SKILL.md 单文件行数　横轴：每次提交（#1 = 9/23，#12 = 11/2）</div>

  <div style="position:relative;margin-top:26px;">
    <div style="display:flex;align-items:flex-end;height:{PLOT_H+56}px;border-bottom:2px solid #D5DBE4;">
      {''.join(cols)}
    </div>
    <div style="position:absolute;left:0;top:22px;width:66.6%;font-size:13.5px;font-weight:700;color:#B0B8C6;letter-spacing:1px;">只加不删 · 9/23 → 10/26 · 33 天</div>
    <div style="position:absolute;left:0;top:-6px;font-size:14px;font-weight:700;color:#8A929E;letter-spacing:1px;">重构前</div>
    <div style="position:absolute;left:67.4%;top:-6px;font-size:14px;font-weight:700;color:#2F6FED;letter-spacing:1px;">重构后</div>
    <div style="position:absolute;left:66.6%;top:0;height:{PLOT_H+56}px;border-left:2px dashed #B9C4D4;"></div>
    <div style="position:absolute;left:68.2%;top:120px;background:#0E1420;color:#fff;
                font-size:14px;font-weight:700;padding:5px 12px;border-radius:20px;white-space:nowrap;">峰值后 −90%</div>
  </div>

  <div style="display:flex;gap:32px;margin-top:24px;font-size:14.5px;color:#5B6577;line-height:1.8;">
    <div>峰值 <b style="color:#16202E;">1297 行 / 52 KB</b><br>每次调用 ≈ 13k token 常驻</div>
    <div>重构后 <b style="color:#16202E;">135 行 / 7.2 KB / ≈2k token</b><br>命令细节拆到 13 份 references，按需加载</div>
    <div>总文档量 <b style="color:#16202E;">1297 行 → 1627 行</b><br>单文件变主文件 + references；内容没删，只换了出现时机</div>
  </div>
</div>
"""
shot("02-growth", fig2, 790)


# ---------------------------------------------------------------- 图3 结构
refs = ["cmd-run", "cmd-plan", "cmd-start", "cmd-handoff", "cmd-review", "cmd-bug",
        "cmd-artifact", "cmd-maintenance", "cmd-run-parallel", "state-schema",
        "errors", "multi-target", "cmd-init"]
chips = "".join(
    f'<div class="mono" style="font-size:12.5px;padding:7px 8px;border-radius:6px;text-align:center;'
    f'background:{"#2F6FED" if r=="cmd-run" else "#E9EDF4"};'
    f'color:{"#fff" if r=="cmd-run" else "#5B6577"};">{r}</div>' for r in refs)

fig3 = f"""
<div style="padding:50px 56px;">
  <div class="kicker">做法</div>
  <h1 style="font-size:40px;line-height:1.35;margin-top:12px;">把说明书拆成「目录 + 单页」</h1>

  <div style="display:flex;align-items:flex-start;gap:20px;margin-top:34px;">

    <div style="width:420px;">
      <div style="font-size:14px;font-weight:800;color:#C0392B;letter-spacing:1px;margin-bottom:12px;">v4 · 一本合订本</div>
      <div style="height:392px;border:2px solid #E5533D;border-radius:12px;background:#FDF1EE;
                  display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;text-align:center;">
        <div class="mono" style="font-size:17px;font-weight:700;">SKILL.md</div>
        <div style="font-size:15px;color:#8A5A4E;margin-top:12px;line-height:2;">
          1297 行 · 52 KB<br>≈13k token<br><br>
          每次触发，整本吞下去<br>只为用其中一节
        </div>
      </div>
    </div>

    <div style="width:56px;text-align:center;font-size:30px;color:#98A1AE;padding-top:200px;">→</div>

    <div style="flex:1;">
      <div style="font-size:14px;font-weight:800;color:#1E7A4D;letter-spacing:1px;margin-bottom:12px;">v5 · 路由 + 按需加载</div>
      <div style="border:2px solid #16202E;border-radius:12px;background:#fff;padding:16px 18px;display:flex;justify-content:space-between;align-items:center;">
        <div class="mono" style="font-size:15px;font-weight:700;">SKILL.md</div>
        <div style="font-size:13px;color:#5B6577;">135 行 · 7.2 KB · 只留命令路由与铁律</div>
      </div>
      <div style="text-align:center;color:#98A1AE;font-size:18px;margin:6px 0;">↓</div>
      <div style="border:1px dashed #C9D2E0;border-radius:12px;background:#F4F6FA;padding:16px;">
        <div style="font-size:12.5px;color:#8A929E;margin-bottom:10px;">references/　本次只读高亮的那一份</div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:7px;">{chips}</div>
      </div>
    </div>

  </div>

  <div style="margin-top:28px;padding:18px 22px;background:#fff;border-left:4px solid #2F6FED;font-size:16px;line-height:1.8;color:#3A4250;">
    砍掉的不是交接信息，是<b>每次都要重付一次的加载成本</b>。
    handoff、bugs、review、lessons 一个都没少。
  </div>
</div>
"""
shot("03-split", fig3, 700)


# ---------------------------------------------------------------- 图4 闭环
steps = [
    ("需求文档", "sean start", "把「想要什么」写成一页，不写在脑子里"),
    ("TDD 任务拆解", "sean plan", "每个 task 有验收标准，能独立交接"),
    ("先写失败的测试", "RED", "测试是规格，不是事后补的证据"),
    ("让它变绿", "GREEN", "只改实现，永不改测试"),
    ("端到端回归", "run", "整个 feature 只跑一次，省 token"),
    ("交接文档", "sean handoff", "文件清单 / 卡点 / 下一步 / 怎么验证"),
    ("下一个人（或模型）", "sean sync", "读完就能接，零提问"),
]
rows = []
for i, (t, tag, note) in enumerate(steps):
    last = i == len(steps) - 1
    dot = "#E5533D" if i in (2, 3) else ("#1E7A4D" if last else "#16202E")
    rows.append(f"""
      <div style="display:flex;gap:20px;align-items:flex-start;">
        <div style="width:150px;text-align:right;padding-top:2px;">
          <div style="font-size:16px;font-weight:800;">{t}</div>
          <div class="mono" style="font-size:11.5px;color:#98A1AE;margin-top:4px;">{tag}</div>
        </div>
        <div style="position:relative;width:2px;background:{'#E3E8EF' if last else '#D5DBE4'};align-self:stretch;">
          <div style="position:absolute;left:-5px;top:4px;width:12px;height:12px;border-radius:50%;background:{dot};"></div>
        </div>
        <div style="flex:1;padding-bottom:{'0' if last else '22px'};font-size:15px;color:#4A5364;line-height:1.6;">{note}</div>
      </div>""")

fig4 = f"""
<div style="padding:52px 56px;">
  <div class="kicker">流程</div>
  <h1 style="font-size:40px;line-height:1.35;margin-top:12px;">一个 feature 走一遍，知识就留下来了</h1>
  <div style="margin-top:32px;">{''.join(rows)}</div>
  <div style="margin-top:26px;padding:14px 20px;background:#F4F6FA;border-radius:10px;font-size:14.5px;color:#5B6577;">
    测试失败则回退到 RED 重来，同一根因最多修 3 轮 —— 回环写进流程，不靠自觉。
  </div>
</div>
"""
shot("04-loop", fig4, 660)


# ---------------------------------------------------------------- 图5 终端引用
fig5 = """
<div style="padding:44px 52px;height:100%;">
  <div style="background:#0A0F18;border:1px solid #222C3C;border-radius:14px;overflow:hidden;height:100%;
              display:flex;flex-direction:column;">
    <div style="height:44px;background:#131A26;display:flex;align-items:center;padding:0 18px;gap:8px;">
      <div style="width:11px;height:11px;border-radius:50%;background:#E5533D;"></div>
      <div style="width:11px;height:11px;border-radius:50%;background:#E5C73D;"></div>
      <div style="width:11px;height:11px;border-radius:50%;background:#3DAE6A;"></div>
      <div class="mono" style="font-size:13px;color:#6F7B90;margin-left:14px;">git log · 2026-10-28 · 598b59d</div>
    </div>
    <div style="padding:26px 28px;font-size:17px;line-height:2.05;color:#C7D0DE;">
      <div style="color:#FF6B52;font-weight:700;">fix(artifact): 修复 check/run 脚本并接入流程</div>
      <div style="margin-top:16px;color:#8B97AA;font-size:15.5px;">
        两个脚本在 v5 state 拆分后失效：仍读 state.json 的 tasks[]，<br>而明细已移到 features/&lt;name&gt;.json。
      </div>
      <div style="margin-top:22px;">
        check 更严重 —— 解析不到产物时报<b style="color:#FF6B52;">假 PASS</b>，把<br>
        「catalog 与 state 不一致」的问题藏起来，<br>
        <b style="color:#FF6B52;font-size:21px;">比直接崩溃更危险。</b>
      </div>
      <div style="margin-top:22px;color:#8B97AA;font-size:15.5px;">
        修复前三个 artifact 相关脚本在 SKILL.md / references / README 中<br>
        均为 0 引用（写好但从未接线）。
      </div>
    </div>
  </div>
</div>
"""
shot("05-quote", fig5, 620, dark=True)
print("done ->", ASSETS)
