# Claridoc · 大白话说明助手

把学校通知、奖助学金办法、医保说明这类公文，改写成能看懂的大白话，并自动抽出**要准备哪些材料**和**原文里的截止时间**。

面向的场景很具体：大一新生第一次碰上助学金、评奖、医保报销这类文件，条款绕、材料多，看完还是不知道要交什么。这个工具把"读懂一份文件"这件事变成一个按钮。

> 全部在本机运行，密钥不进浏览器，原文不上传第三方服务器（除调用模型外）。

---

## 功能

| 功能 | 做什么 |
| --- | --- |
| **用大白话说明** | 粘贴原文，输出三段：大白话说明 / 需要准备的材料 / 截止日期与时间点 |
| **识别照片** | 上传通知的截图或照片，先把字读出来填进输入框，核对后再改写。一次最多 4 张，合计 28 MB |
| **逆向丰富** | 只记得几个要点（"国助、10月20号截止、要交户口本"），让模型扩写成一段完整的说明 |
| **生成流程图** | 需要时才点，把办理步骤画成流程图（Mermaid 渲染），适合贴给同学看 |

**几个刻意的设计：**

- **不编日期**：模型如果写出原文里没有的"某年某月某日"，程序会核对并换成「原文没有这个日期」。宁可留白，也不给一个会让你错过截止日的错日期。
- **密钥隔离**：密钥只从服务端 `.env` 读取，模板和浏览器源代码里都拿不到。
- **照片不落盘**：上传的图片只存在这一次请求的内存里，不写进磁盘，也不进日志。
- **不打印原文**：原文可能包含家庭情况，程序不把全文输出到终端。
- **超长拦截**：超过 8000 字的原文直接拒绝，不调用模型，也不花钱。

---

## 快速开始

需要 Python 3.10+ 和一把自己的 DeepSeek API 密钥（在 [platform.deepseek.com](https://platform.deepseek.com/api_keys) 创建，按用量计费）。

```bash
# 1. 建虚拟环境并装依赖（三个库）
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 2. 复制配置并填入密钥
cp .env.example .env
# 用编辑器打开 .env，在 DEEPSEEK_API_KEY= 后面粘贴密钥

# 3. 启动
.venv/bin/python service.py
```

浏览器打开 <http://127.0.0.1:8713>。

Windows 上对应命令：

```bat
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python service.py
```

Windows 用户也可以直接双击仓库里的 `启动.bat`，它会检查端口、启动服务并自动打开浏览器。

---

## 技术栈

| | |
| --- | --- |
| Web 框架 | Flask 3.1 |
| HTTP | requests |
| 配置 | python-dotenv |
| 模型 | DeepSeek `deepseek-flash`（OpenAI 兼容的 chat completions 接口） |
| 流程图 | Mermaid（前端渲染） |
| 测试 | 标准库 unittest，41 个用例，不调用真实 API |

只有三个第三方依赖，没有前端构建步骤，`git clone` 之后三条命令就能跑。

---

## 目录结构

```
app.py              简版页面：单页，只有"用大白话说明"
service.py          主程序：四个功能都在这个入口里
explainer.py        提示词、调用模型、JSON 解析、日期核对
sample_notice.py    「试用示例」用的虚构通知（不是真实文件）
templates/
  index.html        简版页面
  window.html       主页面
static/
  style.css         配色、排版、窄屏适配
  app.js            字数统计、等待状态、复制结果
tests/              41 个单元测试
启动.bat / 关闭.bat  Windows 一键启动/关闭
.env.example        配置模板，不含真密钥
requirements.txt    三个依赖
```

**建议的阅读顺序**：`service.py` 的 `submit()` 路由 → `explainer.py` 的 `explain_document()` → `explainer.py` 的 `guard_dates()`。

---

## 运行测试

```bash
.venv/bin/python -m unittest discover -s tests -t . -v
```

测试用假的模型回复，覆盖：空原文会报错、编造的日期会被替换、网页上不会出现密钥、超长文本被拦截。**跑测试不花钱。**

---

## 已知限制

- 没有账号系统，也没有次数限制。**不要直接放到公网**——谁都能用，消耗的是部署者自己的 API 余额。
- 没有数据库，不保存历史记录，刷新即清空。
- 一次只处理一份文件，不做批量。
- 模型仍可能理解错条款。**办事以学校或部门的正式文件为准**，这个工具只帮你看懂措辞，不提供法律意见。

---

## License

MIT
