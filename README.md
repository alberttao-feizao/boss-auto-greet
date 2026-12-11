<div align="center">
  <img src="docs/banner.svg?v=5" alt="boss-auto-greet" width="900">
</div>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-2.2.3-4F8CFF?style=flat-square" alt="Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2EA043?style=flat-square" alt="License"></a>
  <a href="requirements.txt"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square" alt="Python"></a>
  <a href="https://github.com/alberttao-feizao/boss-auto-greet/actions/workflows/ci.yml"><img src="https://github.com/alberttao-feizao/boss-auto-greet/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-6E7781?style=flat-square" alt="Platform">
</p>

<p align="center">
  一个给 AI Agent 用的 Skill，帮你在 BOSS 直聘 & 猎聘上按条件打招呼投递。
</p>

## 简介 / Intro

| 中文 | English |
|:---|:---|
| 这个仓库是一个 **Skill**，给 AI Agent 用的。装进 WorkBuddy、Claude Code、Code Blocks 这类支持 Skill 的 Agent 之后，你跟它说清楚想找什么工作、想投哪些平台（**BOSS 直聘** / **猎聘**，可多选，也可执行时再选），它就会自动按条件筛岗位，然后一个一个点「立即沟通 / 聊一聊 / 投简历」。 | This repo is a **Skill** for AI agents. Install it in WorkBuddy, Claude Code, Code Blocks — anything that supports Skills — tell the agent what kind of job you want and which platforms to use (**BOSS Zhipin**, **Liepin**, or both; or pick at runtime), and it filters postings against your conditions and sends greetings on each match. |
| 它能听懂很随意的一句话，比如「我是 2027 届，校招为主，在深圳和上海找 AI 应用开发，只会 Python，实习 350 一天以上，两个平台都投」。说完它会先把拆出来的条件念给你确认，再往下走。 | It understands plain speech: *"I graduate in 2027, mostly campus recruiting, looking for AI application roles in Shenzhen and Shanghai, I only know Python, 350+ a day for internships, both platforms."* It reads the parsed conditions back to you before doing anything else. |
| 招呼语用的是你自己在对应平台（BOSS / 猎聘）里配好的那条，发出去的就是你自己写的那句话。整个流程只做两件事：把符合你条件的岗位找出来，把招呼发出去。 | The greeting it sends is the one you configured in BOSS / Liepin — your own words. The whole pipeline does exactly two things: find the jobs that match your conditions, and send the greeting. |

## 功能效果 / What it does

| 中文 | English |
|:---|:---|
| **爬完一批就投一批**<br>按「一个平台 × 一个方向或一个公司 × 一个城市」分批，每批抓完立刻筛、立刻发，再接着抓下一批。第一封招呼几分钟内就能发出去。 | **Sends as it crawls.**<br>Work is split into batches of one platform, one role or company, and one city. Each batch is crawled, filtered and sent before the next one starts, so the first greeting goes out within minutes. |
| **常用岗位内置搜索词**<br>产品经理、会计、后端开发、AI 应用开发等 29 个岗位都配好了搜索词和标题规则。细分方向会自动拼词：说「AI 产品经理」，它搜「AI 产品」。 | **Built-in role vocabulary.**<br>29 common roles come with search terms and title rules. Modifiers compose automatically: say "AI product manager" and it searches "AI product". |
| **按你的底线筛**<br>薪资低于底线、JD 里点名要求你不会的语言、你不想投的公司和类型，都会被滤掉，不进清单。 | **Filters on your floors.**<br>Below your salary floor, JD explicitly requires a language you don't have, a company or keyword you excluded — filtered out before you ever see it. |
| **发送前先给你看清单**<br>公司、职位、城市、薪资、类型列成一张表，你确认了它才开始点。 | **Shows you the shortlist first.**<br>Company, title, city, salary and job type in one table. Nothing gets clicked until you approve. |
| **批量打招呼**<br>岗位之间随机等 4 到 7 秒，一批最多 25 个，节奏跟手动点差不多。 | **Sends in a human rhythm.**<br>A random 4–7 seconds between jobs, 25 per batch by default. |
| **重复投递自动跳过**<br>每条结果都记在本地，下次跑只补漏，反复跑也不会多发一条。 | **Skips what's already sent.**<br>Every result is logged locally; later runs fill in the gaps and only the gaps. |
| **遇到拦截就停下来**<br>出现验证码、限流或「沟通次数已达上限」时，这一批会立即暂停，并把已发送的数量和原因如实报给你，之后的节奏由你定。 | **Stops and reports.**<br>On a captcha, rate limit or quota warning it pauses the batch and reports exactly how many went out and why it stopped. You decide what happens next. |
| **数据都在你本机**<br>登录状态、求职条件、投递记录，都留在你自己的电脑上。 | **Your data stays on your machine.**<br>Login session, job preferences and send logs all live on your own computer. |

## 如何使用 / How to use

### 前置条件 / Before you start

| 中文 | English |
|:---|:---|
| Python 3.10 或更高版本 | Python 3.10 or newer |
| 电脑上装了 Chrome 或 Edge | Chrome or Edge installed |
| 一个能正常登录的 BOSS 直聘 / 猎聘账号 | A BOSS Zhipin and/or Liepin account you can log into |

### 方法一：把网址发给 Agent / Paste the link into an agent

1. 复制仓库地址：`https://github.com/alberttao-feizao/boss-auto-greet`<br>*Copy the repo address.*
2. 打开任意支持 Skill 的 Agent，比如 WorkBuddy、Claude Code、Code Blocks。<br>*Open any agent that supports Skills.*
3. 把地址粘进对话框，再说一句话：**请调用这个 Skill，我要开始投简历了。**<br>*Paste it into the chat box, then say: "Please use this Skill, I want to start applying."*
4. Agent 会自己把仓库装进技能目录，然后开始问你求职条件。<br>*The agent installs it into its skills folder and starts asking about your job search.*

### 方法二：下载压缩包拖进对话 / Drag the ZIP into the chat

1. 打开仓库页面，点绿色的 **Code** 按钮，选 **Download ZIP**。<br>*On the repo page, click the green **Code** button and choose **Download ZIP**.*
2. 把下载好的压缩包直接拖进 Agent 的对话框。<br>*Drag the downloaded archive into the agent's chat.*
3. 同样说一句：**请调用这个 Skill，我要开始投简历了。**<br>*Then say the same thing: "Please use this Skill, I want to start applying."*

### 接下来会发生什么 / What happens next

<div align="center">
  <img src="docs/workflow.svg?v=5" alt="使用流程：说条件 → 扫码登录 → 抓一批 → 你确认 → 发这一批 → 下一批" width="900">
</div>

| 中文 | English |
|:---|:---|
| **1. 它先问你六个问题**<br>身份（校招、社招还是实习，哪一届）、城市、方向、会哪些语言、薪资底线，以及投哪些平台（BOSS 直聘 / 猎聘，可多选）。没要求的说「都可以」。 | **1. It asks you six things**<br>Status (campus, experienced or intern, and which year), cities, role direction, languages you know, salary floor — and which platforms to use (**BOSS Zhipin**, **Liepin**, or both). Say "anything goes" for what you don't care about. |
| **2. 把搜索词念给你确认**<br>比如你说「AI 产品经理」，它会告诉你准备搜「AI 产品」、标题要含哪些词。规则不合意，当场就能改。 | **2. It reads the search plan back**<br>Say "AI product manager" and it tells you it will search "AI product" and which words a title must contain. Ask it to adjust anything before it starts. |
| **3. 扫码登录所选平台**<br>按你选择的平台（BOSS 直聘、猎聘，或两个平台）提示扫码一次就行，会话留在本地，以后运行无需重复扫码。 | **3. Scan QR code to log in**<br>Log in once for each selected platform (BOSS Zhipin, Liepin, or both). Sessions stay on your machine for future runs. |
| **4. 抓一批、筛一批、把清单列给你看**<br>一个平台、一个方向或一个公司、一个城市，就是一批。平台、公司、职位、城市、薪资列成一张表。第一批会停下来等你点头；想每批都确认也可以。 | **4. It crawls, filters and shows one batch**<br>One platform, one role or company, and one city is one batch, shown as a table of platform, company, title, city and salary. The first batch waits for your approval; you can also ask to approve every batch. |
| **5. 发出这一批，接着抓下一批**<br>用的是你在 BOSS / 猎聘里设好的那条招呼语，原文发出。确认过第一批之后，后面的批次会自动接着来。 | **5. It sends that batch, then moves on**<br>Sending the exact greeting you set in BOSS / Liepin, word for word. Once the first batch is approved, the rest continue automatically. |

### 第一次用之前，建议先做两件事 / Two things to do first

| 中文 | English |
|:---|:---|
| **把默认招呼语和在线简历改好。**<br>工具发的就是你在 BOSS / 猎聘 App 里配的那一条招呼语与在线简历。发出去撤不回来，所以先在 App 里改成你自己想说的话。 | **Fix your default greeting & online resume.**<br>It sends the greeting and online resume configured in the BOSS / Liepin app. A sent greeting cannot be recalled, so update them first. |
| **想清楚不投哪些公司或类型。**<br>外包、代招、你面过的公司，提前说出来，它会直接跳过，省得你事后再手动划掉。 | **Decide what to exclude.**<br>Outsourcing, agency listings, companies you've already interviewed with — say so up front and it skips them for you. |

## 请作者买块肥皂 / Buy me a bar of soap 🧼

<div align="center">

| 中文 | English |
|:---|:---|
| 作者的名字叫「肥皂」。<br>如果它帮你省下了一晚上手动点「立即沟通」的时间，或者某一条招呼刚好换来了你心仪的面试——<br>欢迎扫码请我买块肥皂。肥皂会被用来洗干净下一次 BOSS 改版后失效的选择器。 | The author goes by "Feizao" — literally *soap*.<br>If it saved you an evening of clicking 立即沟通 by hand, or one of those greetings turned into the interview you wanted,<br>feel free to buy me a bar of soap. It goes straight into scrubbing the selectors clean after BOSS's next redesign. |

<img src="docs/donate-wechat.jpg" alt="微信赞赏 / WeChat Pay" width="260">

<sub>祝你早日上岸。可能不是肥皂，但一定是真心感谢。 · <i>Good luck landing the offer. Maybe not soap, but definitely real thanks.</i></sub>

</div>

---

<p align="center">
  <sub>MIT License · <a href="https://github.com/alberttao-feizao">alberttao</a> · 1368396387@qq.com</sub>
</p>
