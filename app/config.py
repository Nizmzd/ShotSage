# -*- coding: utf-8 -*-
"""项目配置：路径、模型服务地址、处理参数。"""
import os
import sys
from pathlib import Path


def _base_dir() -> Path:
    """打包后：EXE 所在目录；源码运行：项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


APP_NAME = "ShotSage"
APP_BRAND = "ShotSage"
APP_TITLE = "ShotSage · 本地 AI 照片检索"
APP_VERSION = "0.6.0"


def _env_dir(name: str, default: Path) -> Path:
    v = os.environ.get(name, "").strip()
    return Path(v).expanduser() if v else default


# 路径可用环境变量覆盖（便于从源码运行、测试隔离、自定义模型/运行时位置）：
#   SHOTSAGE_ROOT / SHOTSAGE_DATA_DIR / SHOTSAGE_MODELS_DIR / SHOTSAGE_LOGS_DIR / SHOTSAGE_LLAMA_DIR
ROOT = _env_dir("SHOTSAGE_ROOT", _base_dir())
# 前端静态文件：打包后在 _internal/app/web，源码在项目 app/web
if getattr(sys, "frozen", False):
    WEB_DIR = Path(getattr(sys, "_MEIPASS", ROOT)) / "app" / "web"
else:
    WEB_DIR = ROOT / "app" / "web"
DATA_DIR = _env_dir("SHOTSAGE_DATA_DIR", ROOT / "data")
MODELS_DIR = _env_dir("SHOTSAGE_MODELS_DIR", ROOT / "models")
LOGS_DIR = _env_dir("SHOTSAGE_LOGS_DIR", ROOT / "logs")
LLAMA_DIR = _env_dir("SHOTSAGE_LLAMA_DIR", ROOT / "runtime" / "llama")
SAMPLE_DIR = DATA_DIR / "samples"
THUMB_DIR = DATA_DIR / "thumbs"
CACHE_DIR = DATA_DIR / "cache"
LANCE_DIR = DATA_DIR / "lancedb"
EXPORT_DIR = DATA_DIR / "exports"

for _d in (DATA_DIR, SAMPLE_DIR, THUMB_DIR, CACHE_DIR, LANCE_DIR, EXPORT_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

VL_URL = os.environ.get("VL_URL", "http://127.0.0.1:8080")
EMB_URL = os.environ.get("EMB_URL", "http://127.0.0.1:8081")
VL_MODEL = "qwen2.5-vl-7b"
EMB_MODEL = "embeddinggemma-300m"
EMBED_DIM = 768
# 运行档位设置：auto=按硬件自动（GPU 足则全量/自动分层，否则 CPU）；cpu=强制纯 CPU
DEFAULT_COMPUTE_MODE = "auto"
TABLE_NAME = "assets"
# 支持的图片格式：常见位图 + 相机 RAW（Sony/Nikon/Canon/Fujifilm 等，由 rawpy/libraw 解码）
BITMAP_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
RAW_EXTS = {
    ".arw", ".srf", ".sr2",                 # Sony
    ".cr2", ".cr3", ".crw",                 # Canon
    ".nef", ".nrw",                         # Nikon
    ".raf",                                 # Fujifilm
    ".dng", ".orf", ".rw2", ".pef", ".srw",
    ".3fr", ".erf", ".kdc", ".mef", ".mos", ".mrw", ".iiq", ".rwl",
}
IMAGE_EXTS = BITMAP_EXTS | RAW_EXTS
MAX_SIDE = 1536
# 检索结果过滤：低于绝对分或低于 top1 的相对比例视为不相关
SEARCH_MIN_SCORE = 0.27
SEARCH_REL_CUTOFF = 0.65
MAX_QUERY_CHARS = 200   # 超过会被截断，避免嵌入模型超 token 上限报错
PREVIEW_DIR = DATA_DIR / "previews"
PREVIEW_MAX_SIDE = 4096  # RAW「查看原图」转换 JPEG 的最大边长
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

# 描述提示词：改这里就是在调识别质量（可版本化对比）
PROMPT_VERSION = "v3"
DESCRIBE_PROMPT = """请仔细、逐项观察这张图片后再回答（先看清再写，不确定就如实说不确定）。
用中文输出 JSON（不要 markdown 代码块、不要多余文字），字段：
scene: 一句话概括（如实说画面类型：人物照/风景/植物/美食/室内/文档截图/夜景/其他 + 主要对象 + 时间/天气氛围；不要硬套模板）
description: 120-200 字的客观描述，逐项覆盖你**确实看到**的内容：
(1) 拍摄视角（航拍/俯拍/平拍/仰拍/特写/翻拍）
(2) 若画面有天空/户外：天空与天气（颜色、云、太阳/光线方向）；没有就写"无天空"
(3) 地面/环境/背景与植被
(4) 水体：画面里只要有水（江/河/湖/海/水库/池塘/瀑布/水面反光），写明水体类型和位置；确实没有水写"无水"
(5) 建筑、道路、桥梁等人工设施（没有写"无"）
(6) 人物：数量、姿态/动作、服饰、表情（没有就写"无人物"）
(7) 画面中清晰可辨的文字；纯文字图片/截图/文档/聊天记录要说明其类型并概述主要文字内容
objects: 画面里确实存在的主要物体/人物/服饰/动物/食物/植物/建筑/水体类型等名词数组（5-15 个，没有的不要写）
text: 图片中能辨认的文字，没有就空字符串
tags: 适合检索的中文标签数组（5-15 个，包含同义/上位词）
【严禁】不要编造画面中不存在的物体、地点、天气或人物；不要用与画面无关的套话；不要根据文件名猜测内容。拿不准的具体身份/地点写"不确定"。"""

# ================= 摄影师视角 · 质量评估（q1） =================
QUALITY_PROMPT_VERSION = "q1"
QUALITY_MIN_SCORE = 0
# 松紧尺度：综合分 → 等级(S/A/B/C/D) 与 结论(好片/一般/废片) 的阈值
QUALITY_THRESHOLDS = {
    "宽松": {"S": 90, "A": 78, "B": 66, "C": 54, "good": 78, "bad": 54},
    "标准": {"S": 92, "A": 82, "B": 72, "C": 62, "good": 82, "bad": 62},
    "严格": {"S": 95, "A": 87, "B": 78, "C": 68, "good": 87, "bad": 68},
}
QUALITY_DEFAULT_STRICTNESS = "标准"
# 各维度权重（总分由加权分 + 客观指标修正得到）
QUALITY_WEIGHTS = {
    "focus": 0.22, "composition": 0.18, "subject": 0.18, "exposure": 0.14,
    "shot_scale": 0.08, "color_light": 0.10, "aesthetic": 0.10,
}
# 参考成熟摄影评价体系（技术质量 + 构图美学 + 主体表达 + 景别视角 + 光影色彩），锚点保持区分度
QUALITY_PROMPT = """你是一位有 15 年经验的摄影评委/图片编辑，请用「摄影师视角」给这张照片做专业、客观、有区分度的质量评分。
评分锚点（必须拉开差距，不要全给高分，也不要把普通随拍一刀切判废片）：
- 90-100：摄影作品级，罕见；技术、构图、主体、光影都很出色
- 80-89：明显的好片，可直接拿出手展示；仅有小瑕疵
- 70-79：合格，日常可发；有 1-2 处可改进
- 60-69：一般偏弱，毛病明显（轻微虚焦/构图松散/曝光偏差/背景乱）
- <60：废片（明显虚焦跑焦、严重过曝/欠曝、构图严重歪斜或杂乱、无主体）
评分通胀控制（重要）：
- 80 分以上只给真正出色的表现；不要把"看着还行"的日常随手拍都给 85+，多数普通照片的维度应在 65-78。
- 每个维度独立严格打分：构图杂乱/主体不清/轻微虚焦/曝光偏差必须打到 60-72 或更低，不能因为其他维度好就抬分。
- overall_score 受最弱维度拖累（木桶效应），不要简单平均虚高。
- 输出前自查：若所有维度都 80+，确认它是否真的达到"可直接拿出手展示"；若不是请下调。
请只输出合法 JSON（不要 markdown 代码块、不要多余文字），结构如下：
{
  "focus": {"score": 0-100, "status": "准确 / 轻微虚焦 / 明显虚焦 / 跑焦（主体不在焦内）", "detail": "对焦判断依据，如焦平面落在哪里、哪里虚了"},
  "composition": {"score": 0-100, "straight": true/false, "tilt": "端正 / 轻微倾斜 / 明显歪斜", "framing": "三分法 / 居中 / 引导线 / 框架式 / 对称 / 留白 / 杂乱 / 其他", "detail": "构图是否端正、地平线/垂直线、画面平衡与裁切"},
  "shot_scale": {"score": 0-100, "type": "特写 / 近景 / 中景 / 全景 / 远景 / 航拍全景 / 微距", "detail": "景别是否合适、是否够丰富好看、有无该近不近/该全不全"},
  "subject": {"score": 0-100, "clarity": "明确 / 一般 / 模糊 / 无主体", "detail": "主体是否清晰突出、背景是否抢戏、有没有明确视觉中心"},
  "exposure": {"score": 0-100, "status": "正常 / 偏暗 / 偏亮 / 高光溢出 / 暗部死黑 / 逆光", "detail": "曝光与明暗层次判断"},
  "color_light": {"score": 0-100, "detail": "色彩、白平衡、光线方向与氛围"},
  "aesthetic": {"score": 0-100, "detail": "整体美感、情绪表达、是否耐看"},
  "overall_score": 0-100,
  "summary": "一句话总评（比如：主体明确但构图略散，光线加分）",
  "strengths": ["优点1", "优点2"],
  "weaknesses": ["缺点1", "缺点2"],
  "repair_suggestion": "给后期/重拍的建议；如果没什么可改就写'基本无需调整'",
  "is_screenshot_or_document": true/false
}
注意：如果图片是截图/文档/聊天记录/证件照式翻拍，也要按画面实际情况打分（通常对焦/曝光/主体可给合理分，但构图/审美按实际评价），不要因为它不是风景人像就自动判废片或高分。只评你看到的，不猜测。"""
