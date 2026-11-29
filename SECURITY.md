# 安全与隐私 / Security & Privacy

## 这个工具会接触什么 / What this tool touches

| 本地文件 | 内容 | 敏感级别 |
|:---|:---|:---|
| `assets/chrome_user_data/` | BOSS 登录会话、Cookie、浏览器指纹 | **等同账号密码** |
| `profile.json` | 你的城市、方向、学历届别、薪资底线 | **个人求职信息** |
| `assets/greet_log.jsonl` | 你投过哪些公司、什么时间投的 | 个人行为记录 |
| `assets/post_data/` | 抓下来的岗位列表 | 公开信息 |

前两项已经在 [`.gitignore`](.gitignore) 里挡好。提交代码前用 `git status` 确认一眼，是最稳妥的习惯——`git add -f` 是唯一能绕过它的路径。

The first two are already excluded by [`.gitignore`](.gitignore). A quick `git status` before committing is the soundest habit — `git add -f` is the only path around it.

---

## 数据流向 / Where data goes

| 中文 | English |
|:---|:---|
| 全部网络流量只流向两个地方：你的浏览器到 `zhipin.com`，以及 `pip install` 时的 PyPI。 | All traffic goes to exactly two places: your browser to `zhipin.com`, and PyPI when you `pip install`. |
| 登录会话、求职条件、投递日志都保存在本机 `assets/` 目录下，留在你自己的电脑上。 | Login session, job preferences and send logs live under `assets/` on your machine, where they stay. |
| 工具本身是一组本地 Python 脚本，你随时可以打开逐行看。 | The tool itself is a set of local Python scripts — open any of them and read line by line whenever you like. |

---

## 报告问题 / Reporting

| 中文 | English |
|:---|:---|
| 涉及**账号泄露、会话外发或数据外发**的问题，请通过仓库的 [Security 标签页](https://github.com/alberttao-feizao/boss-auto-greet/security/advisories/new) 私密报告，或发邮件到 1368396387@qq.com，感谢。 | For issues that could **leak credentials, sessions or data**, please use the repo's [Security tab](https://github.com/alberttao-feizao/boss-auto-greet/security/advisories/new) for a private report, or email 1368396387@qq.com. Thank you. |
| 普通的崩溃、选择器失效、筛选不准，走 [Issues](https://github.com/alberttao-feizao/boss-auto-greet/issues) 就好，都欢迎。 | Ordinary crashes, broken selectors and filtering misses are all welcome in [Issues](https://github.com/alberttao-feizao/boss-auto-greet/issues). |
| 报告里如果需要贴配置或数据，麻烦先换成假数据或打码——你的 `profile.json`、Cookie、手机号和证件信息请只留给自己。 | If a report needs config or data, please redact or replace it with dummy values first — your `profile.json`, cookies, phone number and ID are for your eyes only. |

---

## 留给使用者判断的事 / Judgement calls left to you

| 中文 | English |
|:---|:---|
| **自动化操作与 BOSS 直聘用户协议的关系**，建议自行阅读协议后判断；账号处置的结果由使用者自行承担。 | **How automated interaction relates to BOSS Zhipin's terms** — worth reading the terms and judging for yourself; outcomes for your account rest with you. |
| 4–7 秒的间隔和 25 条的单批上限是刻意设计的节奏，调小意味着用账号风险换速度，改之前请想清楚。 | The 4–7 s delay and 25-send cap are a deliberate pace. Tightening them trades account risk for speed — worth weighing before editing `config.json`. |
| 招呼语发出之后无法撤回，发送前的清单确认是流程里留给你的一道闸门，请善用。 | A sent greeting cannot be recalled. The pre-send shortlist review is the gate left for you — it's there for a reason. |
