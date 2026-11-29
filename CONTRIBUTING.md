# 参与贡献 / Contributing

谢谢你愿意帮这个项目变得更好。这里有几条约定，照着来做，你的改动会更容易被合入，也更容易被后来的人接着维护。

Thank you for helping make this project better. A few conventions below — following them makes your change easier to merge and easier for the next person to build on.

---

## 最需要的帮助 / Where help is needed most

| 中文 | English |
|:---|:---|
| BOSS 的页面时常改版，选择器跟上演进是这个项目最需要的帮助。其次是把文档和边界情况写得更清楚。 | BOSS redesigns its pages from time to time. Keeping the selectors in step is the most valuable help, followed by clearer docs and edge cases. |
| 如果你遇到的是使用问题而不是代码问题，欢迎先提一个 issue 描述现象，我们一起看。 | If you hit a usage problem rather than a code problem, feel free to open an issue describing what you saw — we'll figure it out together. |

---

## 提 Issue 之前 / Before opening an issue

| 中文 | English |
|:---|:---|
| 可以先翻一眼 [`SKILL.md`](SKILL.md) 末尾的「常见问题」表，多数现象那里都有答案；如果没有，欢迎直接提 issue。 | The FAQ table at the end of [`SKILL.md`](SKILL.md) covers most symptoms. If yours isn't there, please just open an issue. |
| 描述 bug 时，方便的话请带上：Python 版本、操作系统、当时的页面截图（记得把姓名和联系方式打码）、完整的终端输出。 | For a bug report, it helps a lot to include: Python version, OS, a screenshot of the page at the time (with your name and contact details redacted), and the full terminal output. |
| **请留意别把 `assets/chrome_user_data/` 里的内容或 `profile.json` 原文贴进 issue。** 那是你的账号登录态和求职信息，它们只适合待在你自己的电脑上。 | **Please take care not to paste anything from `assets/chrome_user_data/` or your raw `profile.json` into an issue.** That is your account session and your job search data — best kept on your own machine. |

---

## 修选择器 / Fixing a selector

| 中文 | English |
|:---|:---|
| 所有 DOM 选择器都集中在 `core/boss_ui.py` 顶部。请尽量改这一个文件，集中维护对后面的人最友好。 | All DOM selectors live at the top of `core/boss_ui.py`. Please keep changes in that one file — central maintenance is kindest to future contributors. |
| 一个选择器尽量给多个候选（CSS 加 XPath 兜底）。BOSS 会做 A/B 测试，不同账号看到的页面结构可能不一样，多给一条路更稳。 | Give each selector several candidates (CSS plus an XPath fallback). BOSS runs A/B tests, so different accounts can see different markup — an extra fallback path makes it sturdier. |
| 提 PR 时如果方便，请说明改版前后页面长什么样、你在哪类账号上验证过、是否两种结构都覆盖到了。这些信息对 review 帮助很大。 | In the PR description, if convenient, describe what the page looked like before and after, which account type you verified on, and whether both markup variants are covered. It makes review much easier. |

---

## 代码约定 / Conventions

| 中文 | English |
|:---|:---|
| 请沿用 `requirements.txt` 里已有的依赖。如果确实需要新增包，PR 里说明一下理由就好。 | Please stick to the dependencies already in `requirements.txt`. If a new package is genuinely needed, just explain why in the PR. |
| 脚本的退出码保持一致：`0` 完成 / `1` 有失败 / `2` 异常 / `4` 熔断。Agent 依赖它们判断下一步。 | Keep the exit-code contract consistent: `0` done / `1` some failures / `2` error / `4` circuit break. Agents rely on these to decide what to do next. |
| 新增「自动点击」行为时，请保留 `--dry-run` 支持。 | When adding auto-clicking behaviour, please keep `--dry-run` working. |
| 现有代码的全部网络访问都只指向 BOSS 自己的页面，新代码请保持这一点。 | All network access in the codebase goes to BOSS's own pages only. Please keep new code the same. |
| 依赖升级请单独开 PR，并说明在真实页面上实测过哪些流程。 | Dependency bumps work best as a dedicated PR, stating which flows you re-tested against live pages. |

### 一条想守住的设计底线 / One line we try to hold

| 中文 | English |
|:---|:---|
| 每一次投递都应该是使用者自己愿意发的。所以「提高并发」「跳过确认」这类方向暂时不会采纳，这是刻意的选择。让流程更快、更聪明的其他改进都非常欢迎。 | Every send should be one the user would make themselves. That's why "raise the concurrency" or "skip the confirmation" won't be adopted for now — it's a deliberate choice. Any other improvement that makes the flow faster or smarter is very welcome. |

---

## 提交前自检 / Before you commit

```bash
git status                      # 确认 profile.json 和 assets/ 下的运行数据没有被暂存
python -m py_compile scripts/*.py core/*.py
```

第一条最重要：`profile.json` 里有你的求职信息，`chrome_user_data/` 里是你的账号登录态。它们只应该待在你自己的电脑上。

The first one matters most: `profile.json` holds your job search data and `chrome_user_data/` holds your account session. Both belong on your own machine only.

提交后如果 CI 亮了红灯，多半是上面这两条之一，看一眼日志就能定位。

If CI turns red after your commit, it's usually one of the two checks above — a quick look at the log pinpoints it.
