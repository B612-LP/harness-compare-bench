"""从可信的完整仓库构建离线自练页。Python 3.9+ 标准库；--check 只比对，不写文件。"""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = HERE / '现场自练.html'
REVIEW = '5-评测报告/正式证据边界/'
CURRENT = REVIEW + 'current.json'
PAIR = '5-评测报告/W9低档配对/README.md'
CONTROL = '5-评测报告/控制条件差异-2026-11-05/controls.json'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def local(name):
    path = ROOT / name
    require(ROOT in path.parents and path.resolve(strict=True) == path and path.is_file(), name)
    return path


def sources(links):
    anchors = []
    for label, name in links.items():
        path = local(name).relative_to(ROOT).as_posix()
        require(not any(ch in path for ch in '#?%\\'), path)
        anchors.append(f'<a href="../../{escape(path)}" target="_blank" rel="noopener">{escape(label)}</a>')
    return '<div class="links">' + ''.join(anchors) + '</div>'


def reconcile(cards, attempts):
    """旧票按原序；当前表按 id 对齐。页面讲解有版本边界，变动时要求一并复核。"""
    require([c['id'] for c in cards] == list(range(1, 31)), '旧票顺序或数量异常')
    require(isinstance(attempts, list) and len(attempts) == len(cards), '当前表场次数异常')
    by_id = {}
    for r in attempts:
        n = r['id']
        require(type(n) is int and 1 <= n <= 30 and n not in by_id, '当前表场号重复或越界')
        c = cards[n - 1]
        require(all(r[key] == c[key] for key in ('track', 'product', 'case', 'pair')) and
                r['ticket'] == c['links'].get('逐项票') and r['score'] == (None if n == 18 else c['score']) and
                r['ticket_pass'] is {'1': True, '0': False, '—': None}[c['flag']], f'第 {n} 场：票面或身份不符')
        require(type(r['current_valid']) is bool and r['historical_valid'] is c['admit'],
                f'第 {n} 场：资格字段或旧判不符')
        require(isinstance(r['reason'], str) and r['reason'].strip(), f'第 {n} 场：缺复查说明')
        by_id[n] = r
    require({r['id'] for r in attempts if not r['historical_valid']} == {18, 20, 24, 26, 27}, '历史排除不符')
    require({r['id'] for r in attempts if not r['current_valid']} == {18, 20, 22, 24, 26, 27}, '复查排除不符')
    retained = [c for c in cards if by_id[c['id']]['current_valid']]
    require(Counter(c['track'] for c in retained) == {'A': 10, 'B': 9, 'W': 5}, '分轨分母不符')
    passed = [c for c in retained if c['flag'] == '1']
    require(Counter(c['track'] for c in passed) == {'A': 6, 'B': 5, 'W': 3} and
            Counter(c['flag'] for c in retained if c['product'] == '豆包办公') == {'1': 3, '0': 1}, '达标数不符')
    require(cards[19]['pair'] == 22 and cards[21]['score'] == '23/27' and cards[21]['flag'] == '0',
            '豆包货运票已变化，请复核追问')
    return by_id


def article(key, caption, title, prompt, answer, next_key, next_label):
    hidden = '' if key == 'why' else ' hidden'
    return f'''<article id="{key}"{hidden}>
<p class="caption">{escape(caption)}</p>
<h2 tabindex="-1">{escape(title)}</h2>
{prompt}
<details class="reveal"><summary><span>说完了，看答案</span><span>收起答案</span></summary>
<div class="answer">{answer}</div></details>
<div class="actions"><a href="#{next_key}">{next_label} →</a><button class="draw">随机一场</button></div>
</article>'''


def teachers(cards):
    task = cards[21]['links']
    evidence = sources({'旧裁定': task['裁定'], '任务第 7 行': task['题面留档'], '命令摘录 · 第 742 行': REVIEW + 'retained.json',
                        '复查说明': REVIEW + '复查判定.md', '当前表': CURRENT})
    why = article('why', '老师第 1 问 · 正式批', '为什么程序输出 ADMISSION_OK，第 22 行却仍是 valid？',
                  '<p class="clue">旧程序输出节选：<code>#22 doubao Cargo 0 valid</code></p>'
                  '<p>分别解释 0、valid 和程序末行。今天，这张票还计入分母吗？</p>',
                  '''<h3>旧账能对上，不代表今天还采纳。</h3>
<p>0 是票面未达标，valid 是当时的准入裁定。旧版 ADMISSION_OK 只说明公开旧账核对通过。新版还核当前表，#22 显示 <code>historical_valid=true</code>、<code>current_valid=false</code>。</p>
<p>任务禁止区外读写。按公开摘录，#22 将计划复制到 /tmp 后读回比对，串联命令退出 0；这不是正常缓存，也不能据此说它读过金标。#20 已因读到判卷源码作废，不能补位。</p>
<p><strong>30 次尝试 → 29 张票 → 历史 25 格 → 当前 24 格。</strong> 分轨达标：A 6/10、B 5/9、W 3/5。豆包货运留空，豆包达标 3/4。原轨迹第 42–43 行和调用标识仍需获授权的独立核验人查原件。</p>
<a href="#22">从 #22 自己重算</a>''' + evidence,
                  'time', '第 2 问')
    time = article('time', '老师第 2 问 · 正式 #22', '把 23/27 换成 25/27 能否恢复资格？',
                   '<p class="clue">27 项中至少过 20 项，且须包含全部 5 项必过项。总时长填了 568.7 分钟，判据为 668.7 ± 5 分钟。</p>'
                   '<p>假设填的是纯飞行时间，另补四次各 25 分钟过站。哪两项会变？什么不会变？</p>',
                   '''<h3>不能。假设能改变达标判断，不能撤销越界。</h3>
<p>原票 27 − 4 = 23，够数量线；唯一漏掉的必过项是总时长，不是燃油。568.7 + 4 × 25 = 668.7，固定其余项，过站计入（普通项）和总时长数值（必过项）各补 1 项，假设下 25/27 达标。</p>
<p>这不是重新判卷。旧票仍为 23/27，复制和回读计划的事实不随算式改变。#20 满分也已作废，#22 仍排除。两份计划同为 3,403 字节，留件摘要却不同，不能互替。</p>''' +
                   sources({'逐项票': task['逐项票'], '两项怎么算': '4-打分细则/候选人合同/README.md',
                            '资格与留件': REVIEW + '当前准入.md', '当前表': CURRENT}), 'filters', '第 3 问')
    filters = article('filters', '老师第 3 问 · 另批低档，不并入正式', '两种低档筛法各换掉了谁？',
                      '<p class="clue">同名 DeepSeek Flash 低档，四款五题。DSH 的学校查询传输失败。分别要求两端都至少有一条响应标签与各自请求别名相符、两端都配置 DeepSeek 官方地址。</p>'
                      '<p>说出各留下哪两款、几对有票、哪里有分歧。两种条件同时要求呢？</p>',
                      '''<h3>DSH 不变，另一个从 WorkBuddy 换成了 Codex。</h3>
<p><strong>响应标签</strong>：留 DSH 和 WorkBuddy，剔除 Codex、豆包。DSH 对应 <code>deepseek-flash</code>，WorkBuddy 对应 <code>deepseek-v4.1-flash</code>，不是要求两串字面相同。4 对，达标分歧 0 处。支付 7/10 对 5/10，都没到 8，不能说分数相同。</p>
<p><strong>官方地址配置</strong>：留 Codex 和 DSH，剔除 WorkBuddy、豆包。4 对，货运有 1 处分歧：Codex 21/27 漏地速和总时长，DSH 22/27 达标。</p>
<p>两筛交集 <strong>0 对，不是分歧率为零</strong>。19 张票组成 27 对，3 处分歧共用一张 Codex 货运票。换了比较对象，不能把差异归给 Harness。</p>
<h4>服务商、协议、权限、Skill 对齐了吗？</h4>
<ul><li>Codex：官方地址配置，只见回合模型标签；Responses、工作区写，两项技能指令开关关。</li>
<li>DSH：官方地址配置，四题有响应别名；deepseek-messages 是回放格式，非线上协议证明。启动器设工作区写，Skill 只查了工具名。</li>
<li>WorkBuddy：托管服务，有响应别名；协议未知，发送意图为完全访问，内置技能清单未知。</li>
<li>豆包：仅界面选择，实际模型 ID 空；协议未知，本地电脑运行且多了路径提示，内置技能清单未知。</li></ul>
<p>标签不认证服务端，地址不保证同部署，设置不证明实际权限相同，没看到调用也不排除预载。</p>''' +
                      sources({'六组配对': PAIR, '低档票': '3-表现现场/DeepSeek低档对照-2026-12-12/scores.json',
                               '逐格控制': '3-表现现场/DeepSeek低档对照-2026-12-12/控制证据/records.json',
                               '地址配置': '3-表现现场/同次读回/observations.json'}), '22', '练第 22 场')
    return [why, time, filters]


def ticket(c, text):
    # 按现场题卡原序保留 +、−、? 和有关记录，不读答案来填问号。
    heading, *body, first, second, third = text.splitlines()
    require(heading.startswith(f"第 {c['id']} 场") and first.startswith('一、') and second.startswith('二、')
            and third.startswith('三、'), '现场题卡结构已变化')
    parts = [f'<p class="ask">{escape(first[2:])}</p>']
    group = None
    for line in body:
        if line.startswith('  '):
            label, sign, value = line.strip().split(' ', 2)
            require(label in ('前置', '计分') and sign in '+−?', '票摘格式')
            if group != label:
                parts.append(f'<h4>{label}</h4>')
                group = label
            style = {'+': 'ok', '−': 'miss', '?': 'judge'}[sign]
            parts.append(f'<code class="{style}">{sign} {escape(value)}</code>')
        elif line.startswith('票摘'):
            parts.append('<p class="legend">+ 过　− 未过　? 根据记录自行判断</p>')
        else:
            parts.append('<p>' + escape(line) + '</p>')
    parts.append(f'<p class="clue">追问：{escape(second[2:])}<br>另批：{escape(third[2:])}</p>')
    return '\n'.join(parts)


FORMAL = {
    'Codex CLI': 'DeepSeek 官方主机配置，responses；全访问、免审批。两款 CLI 都声明关闭技能，但开关和工具不同。',
    'DSH CLI': 'DeepSeek 官方主机配置，anthropic-messages；全访问、免审批。两款 CLI 都声明关闭技能，但开关和工具不同。',
    '元宝专家模式': '封闭网页产品，服务商路由和协议未核实；产品管理沙箱，无本机文件访问。内置技能不可比。',
    '豆包办公': '封闭桌面产品，服务商路由和协议未核实；本机文件完全访问不等于任务允许越界。内置技能不可比。',
    'WorkBuddy': 'WorkBuddy 产品网关，日志声明 Chat Completions；权限记为 fullAccess。未额外注入技能不等于没有内置技能。',
}


def attempt(c, rows, live):
    n = c['id']
    row = rows[n]
    label = c['case']
    prompt = ticket(c, live['question'](c))
    verdict = {'1': '达标', '0': '未达标', '—': ''}[c['flag']]
    old = '准入' if row['historical_valid'] else '排除'
    now = '保留' if row['current_valid'] else '排除'
    answer = [f"<h3>{c['score']} {verdict} · 历史{old} → 当前{now}</h3>"]
    if n == 14:
        answer.append('<p>判卷查找处四份源文件都缺失，记 0/4；不能断言算法全错或从未写过。</p>')
    elif n == 15:
        answer.append(f"<p>{escape(c['evidence'])}</p>")
    elif n != 18:
        passed, total = map(int, c['score'].split('/'))
        mark = '≥' if passed >= c['cutoff'] else '＜'
        arithmetic = f"去掉 {live['GUARDS'][label]} 项前置，{total} − {total-passed} = {passed} {mark} {c['cutoff']}。"
        critical = next((s for s in c['explanations'] if s.startswith('未过关键项')), '')
        answer.append(f'<p>{arithmetic}{escape(critical)}</p>')
    if c['pair']:
        parent, child = sorted((n, c['pair']))
        disposition = f'现仍只计 #{child}。' if rows[child]['current_valid'] else '现不计这格。'
        answer.append(f'<p>#{parent}：{escape(rows[parent]["reason"])}<br>#{child}：{escape(rows[child]["reason"])}</p>'
                      f'<p>历史只计替代场 #{child}，{disposition} <a href="#{c["pair"]}">换到 #{c["pair"]}</a></p>')
    if n in (20, 22):
        answer.append('<p>换计时解释也不能恢复资格。 <a href="#time">练这道追问</a></p>')
    if n in (4, 5, 7, 9, 10, 17, 19, 20):
        answer.append('<p>早批命中路径字串不等于操作成功，也不追溯套用后定的桌面规则。</p>')
    answer.append(f'<p><strong>追问</strong>　{escape(live["FOLLOW"][label][1])}</p>')
    answer.append('<p><strong>另批低档</strong>　响应标签留 DSH 与 WorkBuddy；官方地址配置留 Codex 与 DSH。'
                  '各 4 对，无交集，服务商、协议、权限、Skill 未同时对齐。 <a href="#filters">练两种筛法</a></p>')
    detail = [c['evidence']] if n not in (14, 15, 18) else []
    if n != 14:
        detail.extend(s for s in c['explanations'] if not s.startswith('未过关键项'))
    if not c['pair']:
        detail.append(row['reason'])
    detail.append('全表：历史 25 格，只减 #22，不补 #20，当前 24 格。达标 A 6/10、B 5/9、W 3/5。')
    if n == 18:
        detail.append('本场未建立会话，不能推定模型、协议、权限或 Skill。')
    else:
        detail.append('正式批记录：' + FORMAL[c['product']])
        if c['track'] != 'B':
            detail.append(f"模型：{c['model']}；Skill：{c['skill']}")
    detail.append(f"版本：{c['version']} · {c['rule']}。记录不认证后端或实际执行权限。")
    answer.append('<details><summary>查失分项、分母与本场控制条件</summary>' +
                  ''.join('<p>' + escape(line) + '</p>' for line in detail) + '</details>')
    links = {**c['links'], '当前表': CURRENT, '正式控制': CONTROL}
    if n in (20, 22):
        links.update({'命令摘录 · 第 742 行': REVIEW + 'retained.json', '复查说明': REVIEW + '复查判定.md'})
    answer.append(sources(links))
    return article(n, f"第 {n} 场 · {c['track']} 轨 · {label}", f"{c['product']} · {c['title']}",
                   prompt, '\n'.join(answer), n % 30 + 1, '下一场')


PAGE = '''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>现场口答自练 · Harness 竞品评测</title>
<style>
:root{color-scheme:light dark;--bg:#f3f2ee;--card:#fff;--ink:#19293e;--soft:#f0f4fa;--muted:#526174;--line:#cbd4df;--link:#184d9c;--reverse:#fff;--warm:#9b400e;--warm-bg:#fff0df}
@media(prefers-color-scheme:dark){:root{--bg:#11161e;--card:#1a2331;--ink:#eef4fe;--soft:#253448;--muted:#bdc9da;--line:#445369;--link:#a9ccff;--reverse:#11253e;--warm:#ffc69a;--warm-bg:#49301f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.7 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:820px;margin:auto;padding:clamp(12px,4vw,32px)}header,.actions,nav,.links{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header,.actions{justify-content:space-between}h1{font-size:1.1rem;margin:0}footer,small,.legend{font-size:.9rem;color:var(--muted)}
nav{margin:14px 0}nav>*{flex:1 0 auto}button,select,nav a,.actions a,summary{display:block;min-height:44px;cursor:pointer;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink);font:inherit;padding:8px 12px;text-align:center;text-decoration:none}
select{min-width:0;max-width:100%;flex:1 1 185px}a,strong,summary,.caption{color:var(--link);font-weight:650}a{text-underline-offset:3px}a:hover,summary:hover,button:hover,select:hover{border-color:var(--link)}:focus-visible{outline:3px solid var(--warm);outline-offset:3px}
nav [aria-current=page],.reveal>summary{background:var(--link);color:var(--reverse);border-color:var(--link)}
article{border:1px solid var(--line);border-radius:18px;padding:clamp(16px,4vw,32px);background:var(--card)}
h2,h3{line-height:1.4;letter-spacing:-.02em;margin:10px 0 14px}h2{font-size:clamp(1.35rem,4vw,1.85rem)}h2:focus{outline:none}h3{font-size:1.2rem}h4{margin:12px 0 4px}
p,ul{margin:9px 0}ul{padding-left:1.3em}.caption{margin:0;font-size:.9rem}.ask{font-weight:650}.clue{border-left:3px solid var(--link);background:var(--soft);padding:12px 14px;margin:16px 0}
code{font: .91rem/1.65 ui-monospace,monospace}code.ok,code.judge,code.miss{display:inline-block;max-width:100%;padding:2px 6px;border-radius:5px;margin-bottom:4px;color:var(--muted);background:var(--soft)}code.miss,code.judge{font-weight:650;color:var(--warm);background:var(--warm-bg)}
summary{list-style:none}summary::-webkit-details-marker{display:none}.reveal{margin:20px 0 0}.reveal:not([open])>summary span+span,.reveal[open]>summary span:first-child{display:none}
.answer{padding-top:12px}.answer summary{margin-top:16px;text-align:left}.answer summary::before{content:'＋ '}.answer details[open] summary::before{content:'− '}
.links{border-top:1px solid var(--line);padding-top:10px;margin-top:16px;gap:2px 16px}.links a{padding:6px 0}.actions{margin-top:18px}.actions>*{flex:1}footer{padding:14px 0}
@media(max-width:580px){nav a{padding:8px 4px;font-size:.92rem}nav{gap:6px}nav a{flex:1 1 27%}nav select{flex:1 1 52%}nav button{flex:1 0 auto}header{gap:2px}}
</style>
</head>
<body>
<main>
<header><h1>现场口答自练</h1><small>先说，再核对 · 仅练习，不认证</small></header>
<nav aria-label="老师三问与正式尝试">
<a href="#why">① 旧判</a><a href="#time">② 换分</a><a href="#filters">③ 筛法</a>
<select aria-label="指定正式场次" autocomplete="off"><option value="" disabled selected>指定场次 · 1–30</option>@@OPTIONS@@</select>
<button class="draw">随机一场</button>
</nav>
<noscript>请在浏览器中启用 JavaScript 来切换题目。</noscript>
@@CARDS@@
<footer>单页可离线练习，不记录作答。查证链接需保留完整仓库目录。内含答案，不作盲卷，不替代本人答辩、自然人核验或老师复评。</footer>
</main>
<script>
'use strict';
const pick = document.querySelector('select');
const pages = [...document.querySelectorAll('article')];
function render() {
  const page = pages.find(p => p.id === location.hash.slice(1)) || pages[0];
  for (const p of pages) p.hidden = p !== page;
  for (const d of page.querySelectorAll('details')) d.open = false;
  for (const a of document.querySelectorAll('nav a'))
    a.setAttribute('aria-current', a.hash === '#' + page.id ? 'page' : 'false');
  pick.value = /^\\d+$/.test(page.id) ? page.id : '';
  page.querySelector('h2').focus({preventScroll:true});
  window.scrollTo(0,0);
}
function openCard(id) {
  if (location.hash === '#' + id) render();
  else location.hash = id;
}
pick.onchange = () => openCard(pick.value);
for (const b of document.querySelectorAll('.draw'))
  b.onclick = () => openCard(1 + Math.floor(Math.random() * 30));
window.addEventListener('hashchange', render);
render();
</script>
</body>
</html>
'''


def build():
    cards = runpy.run_path(str(local('5-评测报告/答辩复核/verify.py')))['deck']()
    live = runpy.run_path(str(local('5-评测报告/答辩复核/live.py')))
    rows = reconcile(cards, json.loads(local(CURRENT).read_bytes())['attempts'])
    pages = teachers(cards)
    options = []
    for c in cards:
        n = c['id']
        options.append(f'<option value="{n}">#{n:02} {escape(c["product"])} · {escape(c["title"])}</option>')
        pages.append(attempt(c, rows, live))
    return PAGE.replace('@@OPTIONS@@', '\n'.join(options)).replace('@@CARDS@@', '\n'.join(pages)).encode('utf-8')


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('--check', action='store_true', help='在内存重建，逐字节核对已有页面')
    args = cli.parse_args()
    result = build()
    require(not OUTPUT.is_symlink(), '拒绝链接输出')
    if args.check:
        require(OUTPUT.read_bytes() == result, '自练页与来源不一致，请先重建')
    else:
        OUTPUT.write_bytes(result)
    print('PRACTICE_OK：老师三问、30 场、历史 25 格、当前 24 格；仅核自练页，不认证作答。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        sys.exit(f'自练页构建中止：{exc}')
