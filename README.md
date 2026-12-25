# 错题分析助手（可直接部署）

输入题目文字，或**拖拽 / 点击 / 粘贴上传题目图片**，后端调用智谱 BigModel（纯文本走文本模型，图片走视觉模型），返回正确答案、解题步骤、错因归类、改进建议与薄弱知识点。

- **前端**：纯静态页面（HTML/CSS/JS），可部署到 GitHub Pages。
- **后端**：Flask 接口，保管 API Key 并转发智谱，可部署到 Render（免费档）或其他 Python 平台。

## 目录结构

```
quiz-error-analysis/
├── backend/
│   ├── app.py              # Flask 后端接口（文本 + 图片识别）
│   ├── requirements.txt    # Python 依赖
│   ├── .env.example        # 环境变量模板
│   ├── render.yaml         # Render 部署蓝图（可选）
│   └── Procfile            # 进程启动声明
├── frontend/
│   └── index.html          # GitHub Pages 静态页面（表单 + 拖拽上传 + 错因卡片）
├── .gitignore
└── README.md
```

## 一、部署后端（Render 免费档，推荐）

### 1. 上传代码到 GitHub
1. 新建一个 GitHub 仓库（公开或私有均可）。
2. 把本项目 `backend`、`frontend` 文件夹一起推送上去。
3. 确认 `.gitignore` 已排除 `.env`，**真实 Key 不要提交**。

### 2. 在 Render 创建服务
1. 登录 [Render](https://render.com)，选择 **New → Web Service**，绑定刚才的 GitHub 仓库。
2. 配置：
   - **Root Directory**：`backend`
   - **Runtime**：Python 3
   - **Build Command**：`pip install -r requirements.txt`
   - **Start Command**：`python app.py`
   - **Plan**：Free
3. 在 **Environment** 后台添加环境变量（不要写进代码）：

   | 变量名 | 填写内容 |
   |---|---|
   | `ZHIPU_API_KEY` | 智谱控制台复制的完整 API Key |
   | `ZHIPU_BASE_URL` | `https://open.bigmodel.cn/api/paas/v4` |
   | `ZHIPU_MODEL` | 纯文本模型，如 `GLM-4.7-Flash` |
   | `ZHIPU_VISION_MODEL` | 视觉模型，默认免费 `glm-4v-flash`，也可换 `glm-4.6v-flash` |

   > `PORT` 由 Render 自动注入，无需手动填写。

4. 部署完成后，拿到后端地址，形如：
   `https://quiz-error-analysis-backend.onrender.com`

5. 验证：浏览器访问 `https://你的后端地址/api/health`，返回 `code:0` 及两个模型名即成功。

> 免费档 15 分钟无访问会休眠，首次请求约需 1 分钟冷启动，属正常现象。

## 二、部署前端（GitHub Pages）

1. 打开 `frontend/index.html`，找到脚本中的配置项：
   ```js
   const BACKEND_URL = "https://your-backend.onrender.com";
   ```
   把它改成第一步拿到的真实后端地址（不带结尾斜杠）。
2. 把 `frontend` 目录作为 Pages 发布源：
   - 仓库 **Settings → Pages**，选择对应分支与目录（`frontend` 或根目录，按你的仓库结构）。
   - 发布后拿到 Pages 地址，形如 `https://用户名.github.io/仓库名/`。
3. 打开 Pages 页面：可直接输入题目文字，或把题目图片**拖进上传区**、点击选择、Ctrl+V 粘贴；提交后即可看到解析与错因卡片。

## 三、图片上传说明

- **支持操作**：拖拽到上传区、点击选择文件、页面内直接粘贴（Ctrl+V）。
- **格式**：JPG / PNG / WebP / GIF；单张不超过 5MB；最多 5 张。
- **识别逻辑**：后端检测到图片时自动切换到视觉模型（`ZHIPU_VISION_MODEL`），先读图识别题干、选项、图表，再结合文字作答做分析。
- **文字补充**：图片看不清时，可在「题目文字」框里补充题干；题目文字与图片至少填一项。
- **建议**：截图尽量清晰、光线充足；大图可先压缩后再上传，避免 base64 体积过大导致请求超时。

## 四、接口约定

### `POST /api/analyze`

**请求体**

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| question | string | 条件必填 | 题干；与图片至少填一项 |
| student_answer | string | 否 | 学生作答，可填“未作答” |
| subject | string | 否 | 学科 |
| knowledge_point | string | 否 | 知识点 |
| images | string[] | 否 | 图片 data URL 数组（`data:image/...;base64,...`），最多 5 张 |

**成功返回**

```json
{
  "code": 0,
  "data": {
    "correct_answer": "24 平方厘米",
    "solution_steps": ["长方形面积 = 长 × 宽", "6 × 4 = 24"],
    "error_cause": "计算失误",
    "explanation": "误用周长公式或乘法计算错误。",
    "improvement_suggestion": "先确认求面积还是周长，再列竖式计算。",
    "weak_points": ["长方形面积公式", "两位数乘法"]
  }
}
```

**错因分类**：知识点不会 / 计算失误 / 审题错误 / 粗心记错 / 其他。

## 五、本地开发（可选）

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env   # 填入真实 Key
python app.py
```

本地后端跑在 `http://127.0.0.1:5000`；前端页面把 `BACKEND_URL` 改成该地址即可联调。

## 六、安全注意事项

- API Key 只放在 Render/平台后台环境变量中，**绝不写进前端 JS、不提交到公开仓库**。
- 前端页面不要内置任何 Key；所有智谱调用都经过后端转发。
- 若 Key 泄露，立即在智谱控制台删除该 Key 并新建。

## 七、常见问题

| 现象 | 排查方向 |
|---|---|
| 401 / 鉴权失败 | Key 是否复制完整、是否误删、环境变量是否生效 |
| 模型无权限 / 未开通 | 到智谱控制台开通对应文本/视觉 Flash 模型，核对模型 ID |
| 图片识别不准 / 读不出题干 | 图片是否清晰完整；换用更强视觉模型 `glm-4.6v-flash` |
| 图片请求超时或报错 | 图片过大，先压缩；确认单张 ≤5MB、数量 ≤5 |
| 前端跨域报错 | 后端已启用 `flask-cors`；确认请求地址正确 |
| 首次请求慢 | Render 免费档冷启动，等待约 1 分钟 |
| 模型返回解析失败 | 偶发情况，重新提交即可；代码已兼容 JSON 代码块 |
