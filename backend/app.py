"""
错题分析后端服务
- 接收网页提交的题目、学生作答与题目图片（可拖拽上传）
- 有图片时走智谱视觉模型（多模态），纯文本时走文本模型
- 返回正确答案、解题步骤、错因归类、解析、改进建议、薄弱知识点

部署：Render / Railway / 云主机均可，环境变量在平台后台配置。
"""

import os
import re
import json
import base64
from dotenv import load_dotenv
from flask import Flask, request, jsonify
from flask_cors import CORS
from openai import OpenAI, OpenAIError

# 本地开发时读取 .env；线上环境变量由平台注入
load_dotenv()

app = Flask(__name__)

# 允许前端静态站点（GitHub Pages）跨域访问；生产可把 ORIGINS 改成你的 Pages 地址
CORS(app, resources={r"/api/*": {"origins": "*"}})

# ============ 配置（全部从环境变量读取，不要把 Key 写进代码） ============
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
ZHIPU_BASE_URL = os.getenv("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
ZHIPU_MODEL = os.getenv("ZHIPU_MODEL", "GLM-4.7-Flash")
# 有图片时使用的视觉模型（默认免费的 GLM-4V-Flash）
ZHIPU_VISION_MODEL = os.getenv("ZHIPU_VISION_MODEL", "glm-4v-flash")
# Render / 云平台会注入 PORT，本地默认 5000
PORT = int(os.getenv("PORT", "5000"))

# 图片限制
MAX_IMAGES = 5
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 单张 5MB

client = OpenAI(api_key=ZHIPU_API_KEY, base_url=ZHIPU_BASE_URL)

# 允许的错因分类（与提示词保持一致）
ALLOWED_ERROR_CAUSES = [
    "知识点不会",
    "计算失误",
    "审题错误",
    "粗心记错",
    "其他",
]

SYSTEM_PROMPT = """你是一名严谨的教学错题分析助手。请基于题目、学生答案和学科信息完成错题分析；题目可能来自上传的图片，请先仔细读图识别题干、选项与图表。

必须严格按以下 JSON 结构输出，不要输出 Markdown、不要额外解释文字：
{
  "correct_answer": "正确答案",
  "solution_steps": ["步骤1", "步骤2", "步骤3"],
  "error_cause": "知识点不会 / 计算失误 / 审题错误 / 粗心记错 / 其他 五选一",
  "explanation": "简要说明学生错在哪里，80字以内",
  "improvement_suggestion": "一句话改进建议",
  "weak_points": ["薄弱知识点标签1", "薄弱知识点标签2"]
}

要求：
1. error_cause 必须从给定五类中选择，不得自创类别。
2. 若学生答案正确，error_cause 填“其他”，explanation 说明“回答正确”。
3. solution_steps 为数组，每步一句话。
4. weak_points 为字符串数组，最多 3 个标签。
5. 内容贴合学科，简洁准确，适合学生复盘。
6. 若图片模糊无法辨认题干，correct_answer 填“无法识别”，explanation 说明图片不清晰。"""


def parse_model_json(content: str) -> dict:
    """从模型返回内容中提取 JSON，兼容 ```json 代码块包裹的情况。"""
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?", "", text)
    text = re.sub(r"```$", "", text).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]

    return json.loads(text)


def validate_images(images):
    """校验图片列表，返回 (clean_images, error_message)。

    入参 images 为 data URL 数组，形如 data:image/jpeg;base64,xxxx。
    """
    if images is None:
        return [], None
    if not isinstance(images, list):
        return [], "images 必须为数组"
    if len(images) > MAX_IMAGES:
        return [], f"最多上传 {MAX_IMAGES} 张图片"

    cleaned = []
    for idx, item in enumerate(images):
        if not isinstance(item, str) or not item.startswith("data:image/"):
            return [], f"第 {idx + 1} 张图片格式不合法"
        match = re.match(r"^data:image/(png|jpe?g|webp|gif);base64,(.+)$", item, re.S)
        if not match:
            return [], f"第 {idx + 1} 张图片仅支持 png/jpg/webp/gif"
        try:
            raw = base64.b64decode(match.group(2))
        except Exception:
            return [], f"第 {idx + 1} 张图片编码无法解析"
        if len(raw) > MAX_IMAGE_BYTES:
            return [], f"第 {idx + 1} 张图片超过 5MB"
        cleaned.append(item)
    return cleaned, None


def build_messages(question, student_answer, subject, knowledge_point, images):
    """根据是否有图片，构造纯文本或多模态消息列表。"""
    text_part = (
        f"学科：{subject or '未填写'}\n"
        f"涉及知识点：{knowledge_point or '未填写'}\n"
        f"题目：{question or '见图片'}\n"
        f"学生答案：{student_answer or '未作答'}\n"
        f"请按约定 JSON 格式输出错题分析。"
    )

    if images:
        content = [{"type": "text", "text": text_part}]
        for img in images:
            content.append({"type": "image_url", "image_url": {"url": img}})
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ], ZHIPU_VISION_MODEL

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text_part},
    ], ZHIPU_MODEL


def analyze_question(question, student_answer, subject, knowledge_point, images):
    """调用智谱模型，返回结构化错题分析结果。"""
    messages, model = build_messages(
        question, student_answer, subject, knowledge_point, images
    )

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.3,
        response_format={"type": "json_object"},
    )

    content = response.choices[0].message.content or ""
    result = parse_model_json(content)

    # 校验错因分类，非法值兜底为“其他”
    if result.get("error_cause") not in ALLOWED_ERROR_CAUSES:
        result["error_cause"] = "其他"

    # 兜底字段，避免前端取空报错
    result.setdefault("correct_answer", "")
    result.setdefault("solution_steps", [])
    result.setdefault("explanation", "")
    result.setdefault("improvement_suggestion", "")
    result.setdefault("weak_points", [])

    return result


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    """网页提交题目接口。

    请求 JSON：
    {
      "question": "题干（与图片至少填一项）",
      "student_answer": "学生作答（可选，可填未作答）",
      "subject": "学科（可选）",
      "knowledge_point": "知识点（可选）",
      "images": ["data:image/jpeg;base64,..."]  // 可选，最多 5 张
    }
    """
    if not ZHIPU_API_KEY:
        return jsonify({"code": 1, "message": "服务端未配置 ZHIPU_API_KEY"}), 500

    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    student_answer = (payload.get("student_answer") or "").strip()
    subject = (payload.get("subject") or "").strip()
    knowledge_point = (payload.get("knowledge_point") or "").strip()
    images = payload.get("images")

    images, img_err = validate_images(images)
    if img_err:
        return jsonify({"code": 1, "message": img_err}), 400

    if not question and not images:
        return jsonify({"code": 1, "message": "请填写题目或上传题目图片"}), 400

    try:
        result = analyze_question(
            question, student_answer, subject, knowledge_point, images
        )
        return jsonify({"code": 0, "data": result})
    except OpenAIError as e:
        return jsonify({"code": 2, "message": f"模型调用失败：{str(e)}"}), 502
    except json.JSONDecodeError:
        return jsonify({"code": 3, "message": "模型返回内容解析失败，请重试"}), 502
    except Exception as e:  # 兜底
        return jsonify({"code": 4, "message": f"服务器内部错误：{str(e)}"}), 500


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "code": 0,
        "message": "ok",
        "text_model": ZHIPU_MODEL,
        "vision_model": ZHIPU_VISION_MODEL,
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=False)
