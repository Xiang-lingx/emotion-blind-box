# 部署到云（电脑关机也能访问）

> 目标：把服务放到公网，得到 `https://xxx.onrender.com` 这样的固定地址，
> 电脑关机、断网都不影响别人访问。

## 为什么不能只靠本机

本机方案是「电脑跑服务 → SSH 隧道 → 公网域名」，电脑一关就断。
云部署是把服务放到别人机房里，24 小时在线。

## 前置：一个 GitHub 账号

Render 通过 GitHub 拉代码，所以代码要先放到 GitHub。

1. 注册 https://github.com（没有就注册一个，邮箱即可）
2. 右上角 **+** → **New repository**
3. 名字填 `emotion-blind-box`，选 **Public**（免费），点 **Create repository**
4. 进入仓库后点 **uploading an existing file**
5. 把本目录 `deploy/` 里的**全部内容**拖进去：
   - `src/` 文件夹（整个）
   - `requirements.txt`
   - `render.yaml`
   - `Procfile`
6. 点 **Commit changes**

> ⚠️ 千万不要上传 `key.txt`。本目录已经不含它；如果你自己复制过，删掉再上传。

## 部署：Render

1. 打开 https://render.com，点 **Get Started**，用 **GitHub 登录**
2. 点 **New +** → **Web Service**
3. 选刚才的 `emotion-blind-box` 仓库，点 **Connect**
4. Render 会自动读 `render.yaml`，确认这几项：
   - Runtime：**Python**
   - Build Command：`pip install -r requirements.txt`
   - Start Command：`python src/server.py`
   - Plan：**Free**
5. 往下找 **Environment Variables**，加一条：
   - Key：`DEEPSEEK_API_KEY`
   - Value：你的 `sk-...`（和本地 `key.txt` 里那串一样）
6. 点 **Deploy Web Service**

等 2–5 分钟，状态变成 **Live**，页面顶部会显示地址，形如：

```
https://emotion-blind-box-xxxx.onrender.com
```

打开这个地址，能看到首页就成功了。

## 验证

浏览器访问 `你的地址/api/health`，应该返回：

```json
{"ok": true, "app": "情绪盲盒", "ai": {"provider": "deepseek", "model": "deepseek-chat", "online": true}}
```

`provider` 是 `deepseek` 说明真 AI 通了；是 `rule` 说明 Key 没配好，回到第 5 步检查。

## 免费版的三个限制

| 限制 | 影响 | 应对 |
|---|---|---|
| **15 分钟无访问就休眠** | 下次打开要等 30–60 秒唤醒 | 答辩前 10 分钟先访问一次“热身” |
| **数据不持久** | 服务重启后，之前的情绪记录会清空 | 演示够用；要长期保存需付费挂持久盘 |
| **每月 750 小时** | 单实例全天跑约 730 小时，够用 | 不要同时开多个服务 |

## 拿到地址之后

1. 用新地址重新生成二维码（我可以帮你生成，替换进设计说明）；
2. 本地 `key.txt` 提交前删掉；
3. 本机的 serveo 隧道可以停掉，不再需要。

## 备选：Railway

如果 Render 注册卡住，Railway 也行：

1. https://railway.app 用 GitHub 登录
2. New Project → Deploy from GitHub repo → 选仓库
3. Railway 自动识别 `Procfile`，直接部署
4. 在 Variables 里加 `DEEPSEEK_API_KEY`

Railway 免费额度是 500 小时/月，比 Render 少，但部署更快。
