# -*- coding: utf-8 -*-
"""AI 专题评审：摄影门类预设 + 用户自定义自然语言标准。

与导入时自动运行的「摄影师视角」通用质量评估相互独立：
- 通用质量（app/quality.py）：对焦/构图/景别/主体/曝光/光影/审美，导入即评，用于日常筛选。
- 专题评审（本模块）：按具体摄影门类的差异化标准（人像的眼神光/表情瞬间、风光的时机与层次、
  建筑的水平垂直与几何等）或在用户自然语言标准（支持提及权重）下再评一次；**只在用户手动圈选
  一批照片后触发**，走后台任务队列，结果按专题分排序，作为「这个用途/这组标准下挑哪几张」的依据。
"""
import json
import re
import time
from typing import Any

from . import config, models_client

VERDICT_LABELS = ["推荐", "可选", "淘汰"]
RECOMMEND_MIN = 80
OK_MIN = 60

PRESETS: list[dict] = [
    {
        "id": "portrait", "name": "人像摄影", "icon": "🧑", "tag": "眼神 · 表情 · 肤质光线",
        "desc": "人像/写真/日常人物照片：看眼睛是否合焦有眼神光、表情瞬间是否自然、面部光线与肤色、姿态线条、背景干净程度。",
        "dimensions": [
            {"key": "eye_focus", "name": "眼部对焦与眼神光", "weight": 22,
             "hint": "瞳孔/睫毛是否清晰合焦，有无眼神光；焦点落在耳朵、鼻尖或背景要明显扣分，闭眼/半眨眼按硬伤处理"},
            {"key": "expression", "name": "表情与情绪瞬间", "weight": 22,
             "hint": "神态自然放松、有情绪感染力；僵硬、假笑、表情尴尬或抓拍的瞬间不完整要扣分"},
            {"key": "skin_light", "name": "面部光线与肤色肤质", "weight": 20,
             "hint": "面部光线柔和有方向（蝴蝶光/侧逆光/窗光加分），肤色自然不灰不脏不偏色；顶光阴阳脸、油光过重、磨皮过度扣分"},
            {"key": "pose_frame", "name": "姿态线条与构图裁切", "weight": 18,
             "hint": "姿态舒展有线条感，人物占比合适；避免关节处、头顶/下巴生硬裁切，人物视线方向留白合理"},
            {"key": "background", "name": "背景与环境关系", "weight": 10,
             "hint": "背景干净不抢戏、无杂乱路人/杂物穿头，虚化适度，人物与环境协调"},
            {"key": "tone_retouch", "name": "影调与后期质感", "weight": 8,
             "hint": "整体色调与影调统一、后期自然；肤色、高光与细节保留是否得当"},
        ],
    },
    {
        "id": "wedding", "name": "婚纱 / 婚礼", "icon": "💍", "tag": "情绪瞬间 · 仪式故事 · 新人状态",
        "desc": "婚礼/婚纱/订婚/领证等纪实与摆拍：既看新人状态与造型，也看情绪瞬间、仪式流程、光线氛围和画面故事性。",
        "dimensions": [
            {"key": "emotion_moment", "name": "情绪瞬间与抓拍时机", "weight": 26,
             "hint": "是否捕捉到真实动人的情绪瞬间（对视、落泪、大笑、拥抱、交换戒指等），时机是否精准、不可复制"},
            {"key": "couple_state", "name": "新人状态与造型", "weight": 20,
             "hint": "表情、仪态、婚纱/礼服/妆发是否整洁到位；有无闭眼、表情管理失败、衣物褶皱杂乱"},
            {"key": "story_composition", "name": "画面叙事与构图", "weight": 20,
             "hint": "人物主次与关系清楚、前景/陪体烘托故事、构图饱满不松散；摆拍动作自然不僵硬"},
            {"key": "light_atmosphere", "name": "光线与氛围", "weight": 18,
             "hint": "现场光线/逆光/烛光/舞台光是否服务于情绪，曝光准确、氛围浪漫或庄重；避免杂乱色光与闪光灯生硬"},
            {"key": "detail_environment", "name": "环境与细节呈现", "weight": 10,
             "hint": "场地布置、花艺、戒指/头纱等细节是否干净有序，背景宾客/杂物是否干扰主体"},
            {"key": "tone_finish", "name": "整体影调与质感", "weight": 6,
             "hint": "色调统一、后期自然，画质清晰；符合婚礼影像的耐看质感"},
        ],
    },
    {
        "id": "landscape", "name": "风光摄影", "icon": "🏞️", "tag": "光线时机 · 层次 · 主体",
        "desc": "自然风光/城市远景/山湖海：看光线时机、前景中景远景的层次、地平线水平、色彩与主体，判断是否值得作为风光成片或壁纸。",
        "dimensions": [
            {"key": "light_timing", "name": "光线与拍摄时机", "weight": 24,
             "hint": "是否抓住金色时刻/蓝调/雨后/云隙光等好时机；平光、正午硬光但层次好可给中上，完全没有光感要扣分"},
            {"key": "layers_depth", "name": "前景中景远景层次", "weight": 22,
             "hint": "有无清晰前景引导、中景主体、远景延伸；画面平淡只拍一片远景或缺少空间纵深要扣分"},
            {"key": "composition", "name": "构图与地平线", "weight": 20,
             "hint": "地平线/海平面是否水平，三分、引导线、框架、对称等构图是否有效，主体位置与留白是否讲究"},
            {"key": "subject_focus", "name": "视觉主体与焦点", "weight": 14,
             "hint": "是否有明确视觉中心（山峰、湖泊、树木、建筑、光影等），焦点位置正确、清晰度足够"},
            {"key": "color_tone", "name": "色彩影调与氛围", "weight": 12,
             "hint": "色彩层次丰富且不俗艳、冷暖与对比协调、氛围统一，后期空间与动态范围表现"},
            {"key": "tech_clean", "name": "技术质量与画面洁净", "weight": 8,
             "hint": "曝光与高光/暗部保留得当、无噪点糊片、无明显镜头眩光污点、构图边缘干净"},
        ],
    },
    {
        "id": "architecture", "name": "建筑 / 城市", "icon": "🏙️", "tag": "透视水平 · 线条几何 · 光影",
        "desc": "建筑外观、室内空间、城市街景建筑：看透视与水平垂直、线条几何秩序、光影、主体完整度与干扰物。",
        "dimensions": [
            {"key": "perspective_level", "name": "水平垂直与透视控制", "weight": 24,
             "hint": "竖线是否垂直、水平线是否水平、透视是否合理（广角仰拍是否严重畸变）；歪斜明显要扣分"},
            {"key": "geometry", "name": "线条几何与构图秩序", "weight": 22,
             "hint": "对称、重复、引导线、框架、几何切割是否形成秩序与节奏感；画面是否有设计感而非随手拍"},
            {"key": "light_shadow", "name": "光影与材质表现", "weight": 20,
             "hint": "建筑光影（侧面光/逆光/夜景灯/倒影）是否强化体量，材质细节是否清晰；平淡顶光要扣分"},
            {"key": "subject_integrity", "name": "主体完整与焦点", "weight": 16,
             "hint": "主体建筑是否完整不被生硬切头切尾，视觉焦点明确、细节锐利"},
            {"key": "context_clean", "name": "环境干扰与色彩", "weight": 12,
             "hint": "路人、车辆、杂乱招牌/电线/垃圾桶等干扰是否过多，色彩是否统一、建筑与环境是否协调"},
            {"key": "tone_post", "name": "后期与整体质感", "weight": 6,
             "hint": "高光/暗部保留、透视与色彩后期、整体完成度"},
        ],
    },
    {
        "id": "wildlife", "name": "动物 / 鸟类", "icon": "🦅", "tag": "眼神合焦 · 瞬间姿态 · 背景干净",
        "desc": "野生动物、鸟类、宠物抓拍：看重眼睛合焦与眼神光、动作/飞行瞬间、主体占比与遮挡、背景虚化干净程度。",
        "dimensions": [
            {"key": "eye_sharp", "name": "眼部合焦与眼神光", "weight": 26,
             "hint": "动物/鸟类眼睛是否清晰合焦、有眼神光；焦点落在羽毛/身体而眼睛虚要明显扣分"},
            {"key": "action_moment", "name": "姿态与瞬间抓拍", "weight": 22,
             "hint": "展翅、捕食、回眸、跳跃、互动等精彩瞬间；静态呆板或动作半成品扣分"},
            {"key": "subject_presence", "name": "主体占比与完整性", "weight": 18,
             "hint": "主体在画面中的大小与位置是否合适、不被遮挡/不裁断关键部位、视线方向留白是否合理"},
            {"key": "background", "name": "背景干净与分离度", "weight": 16,
             "hint": "背景是否干净柔和、无杂乱树枝/游客/人工设施干扰，主体与背景分离是否清晰"},
            {"key": "detail_light", "name": "细节与光线", "weight": 12,
             "hint": "羽毛/毛发/皮肤质感与色彩是否细腻，光线是否照亮主体、曝光准确（高光不过曝、暗部有细节）"},
            {"key": "tech_quality", "name": "技术质量", "weight": 6,
             "hint": "快门是否冻结动作、噪点与抖动控制、裁切后分辨率是否够用"},
        ],
    },
    {
        "id": "flora", "name": "植物 / 花卉", "icon": "🌿", "tag": "花蕊焦点 · 微距质感 · 虚化配色",
        "desc": "花卉、树叶、多肉、微距植物与自然小品：看焦点是否落在花蕊/主体、微距细节、背景虚化与色彩搭配、构图留白。",
        "dimensions": [
            {"key": "focus_detail", "name": "焦点与微距细节", "weight": 26,
             "hint": "焦点是否落在花蕊/花瓣边缘/叶脉等关键部位，细节锐利；整体偏软、焦平面错误要扣分"},
            {"key": "background_bokeh", "name": "背景虚化与干净度", "weight": 22,
             "hint": "背景是否虚化柔和、色块与光斑好看且不抢戏；杂乱枝干/泥土/路人要扣分"},
            {"key": "light_translucency", "name": "光线与通透感", "weight": 18,
             "hint": "逆光/侧逆光是否拍出花瓣叶片通透质感，光线柔和有方向；顶光死白或欠曝发灰扣分"},
            {"key": "composition", "name": "构图与留白", "weight": 16,
             "hint": "主体位置、花枝走向、留白与陪体搭配是否有呼吸感与美感；塞满画面无主次扣分"},
            {"key": "color_harmony", "name": "色彩搭配", "weight": 12,
             "hint": "花色与背景、绿叶关系是否和谐不俗艳，白平衡准确、色彩有层次"},
            {"key": "finish", "name": "整体完成度", "weight": 6,
             "hint": "曝光、背景洁净、后期自然；是否可作为植物图鉴/壁纸/花卉成片"},
        ],
    },
    {
        "id": "food", "name": "美食摄影", "icon": "🍜", "tag": "食欲感 · 摆盘构图 · 光线质感",
        "desc": "餐厅菜品、家常菜、烘焙甜品、饮品：看是否有食欲感（色泽/热气/质感）、摆盘与构图、光线方向、背景道具搭配。",
        "dimensions": [
            {"key": "appetite", "name": "食欲感与色泽质感", "weight": 26,
             "hint": "食物色泽诱人、油润/酥脆/汁水/热气等质感是否拍出来；发灰、干瘪、油腻过头或颜色失真扣分"},
            {"key": "light_direction", "name": "光线与明暗层次", "weight": 20,
             "hint": "侧逆光/窗光是否勾勒食物质感与高光，暗部不过死、高光不溢出；硬闪光灯直打扣分"},
            {"key": "plating_shot", "name": "摆盘与拍摄角度", "weight": 20,
             "hint": "摆盘整洁有主次，拍摄角度选择（45°/俯拍/平拍）是否合适，主体菜占比与焦点是否恰当"},
            {"key": "composition", "name": "构图与场景搭配", "weight": 16,
             "hint": "餐具、桌布、道具、环境是否服务主体且不杂乱，构图平衡有氛围（餐厅/厨房/野餐等）"},
            {"key": "color_bg", "name": "色彩与背景", "weight": 12,
             "hint": "食物/餐具/背景色彩搭配协调、背景干净不抢戏，白平衡准确"},
            {"key": "finish", "name": "清晰度与完成度", "weight": 6,
             "hint": "对焦清晰、细节锐利、后期自然；是否可直接用于菜单/社交分享"},
        ],
    },
    {
        "id": "street", "name": "街头 / 纪实", "icon": "📷", "tag": "决定性瞬间 · 故事情绪 · 光影层次",
        "desc": "街头人文、扫街、纪实抓拍：看决定性瞬间、人物与环境的呼应和故事感、构图层次与光线氛围。",
        "dimensions": [
            {"key": "decisive_moment", "name": "决定性瞬间", "weight": 26,
             "hint": "是否抓住不可重复的关键瞬间（动作高潮、眼神交汇、人物与背景巧合关系）；摆拍感或时机散掉扣分"},
            {"key": "story_emotion", "name": "故事感与情绪", "weight": 22,
             "hint": "画面能让人读出发生了什么、人物情绪与关系；空洞无信息量扣分"},
            {"key": "composition_layers", "name": "构图与前后景层次", "weight": 20,
             "hint": "主体在杂乱环境中是否突出，前景/中景/背景层次、框架、引导线、遮挡关系运用是否有效"},
            {"key": "light_moment", "name": "光线与氛围", "weight": 16,
             "hint": "侧逆光、阴影、雨雾、夜色等光线是否为故事加分，影调氛围统一"},
            {"key": "color_bw", "name": "色彩或黑白影调", "weight": 10,
             "hint": "色彩是否有情绪与对比或黑白灰层次是否扎实；杂乱刺眼色块扣分"},
            {"key": "tech", "name": "技术完成度", "weight": 6,
             "hint": "主体合焦、曝光与快门时机得当、构图边缘干净"},
        ],
    },
]

_PRESET_MAP = {p["id"]: p for p in PRESETS}

SYSTEM_PROMPT = "你是严谨、经验丰富的摄影评委与图片编辑，只依据画面实际可见内容评审，只输出合法 JSON。"


def list_presets() -> list[dict]:
    out = []
    for p in PRESETS:
        out.append({
            "id": p["id"], "name": p["name"], "icon": p["icon"], "tag": p["tag"], "desc": p["desc"],
            "dimensions": [{"key": d["key"], "name": d["name"], "weight": d["weight"], "hint": d["hint"]}
                           for d in p["dimensions"]],
        })
    return out


def get_preset(preset_id: str) -> dict | None:
    return _PRESET_MAP.get(preset_id)


def build_preset_prompt(preset: dict) -> str:
    dims = "\n".join(
        f"- [{d['key']}] {d['name']}（权重 {d['weight']}%）：{d['hint']}" for d in preset["dimensions"]
    )
    keys = "、".join(f'"{d["key"]}"' for d in preset["dimensions"])
    return f"""你是资深摄影评委，请只针对「{preset['name']}」这一摄影门类评审这张照片。
门类说明：{preset['desc']}

评审维度（按括号内权重综合，各维度 0-100 分；必须严格按锚点拉开差距，防评分通胀）：
{dims}

打分锚点（防虚高）：
- 90-100：该门类作品级，罕见，技术/表达/美感都出色；
- 80-89：明显优秀，可直接拿出手/投稿，仅有小瑕疵；
- 70-79：良好，有明确亮点但有 1-2 处可改进；
- 60-69：及格偏弱，存在明显不足；
- 60 以下：不符合该门类要求或存在题材硬伤（如人像眼睛脱焦/闭眼、风光地平线严重歪斜/无主体、鸟类眼睛虚、建筑严重歪斜、美食毫无食欲感等）。

请只输出合法 JSON（不要 markdown 代码块、不要多余文字），结构如下：
{{
  "dimensions": [
    {{"key": "维度key（必须从 {keys} 中取值）", "name": "维度名", "score": 0-100, "reason": "评分依据，写清画面里看到了什么"}}
  ],
  "overall_score": 0-100,
  "verdict": "推荐 / 可选 / 淘汰",
  "summary": "一句话总评，说明最适合用来做什么或为什么不行",
  "strengths": ["优点1", "优点2"],
  "weaknesses": ["不足1", "不足2"],
  "suggestion": "给摄影师的挑选/后期/重拍建议（无则写'基本无需调整'）",
  "best_for": "适合的用途，如 主图/封面/朋友圈/备选/不适合"
}}
注意：只评画面里真实存在的内容，不猜测地点人物身份，不编造；如果图片明显不属于该门类（例如用风光标准评一张人像），overall_score 要给低分并在 summary 说明。"""


def build_custom_prompt(user_prompt: str) -> str:
    return f"""用户有自己明确的选片/评审标准，请严格按用户标准来评。用户标准与本提示词里的通用建议冲突时，一律以用户标准为准。

【用户标准（自然语言，可能包含维度与权重）】
\"\"\"
{user_prompt.strip()}
\"\"\"

请这样处理：
1. 把用户标准拆解为 3-5 个可打分的维度（尽量沿用用户的说法；如果用户写了权重/百分比就按用户的权重；没写就按重要程度合理分配权重，权重用 0-100 的相对数值表示）。
2. 每个维度按用户标准给 0-100 分，并写出画面依据（只写确实看到的）。
3. overall_score 用这些维度的加权平均得出，并按以下锚点防虚高：
   - 85-100：完全符合且表现出色；
   - 70-84：符合但还有可提升处；
   - 55-69：勉强沾边，只满足部分要求；
   - 55 以下：不符合用户要求。
4. verdict 按综合分给：≥80 推荐 / 60-79 可选 / <60 淘汰（若用户自己定义了档位名称，用用户的档位并尽量对应到这三档）。
5. 用户标准没有提到的通用摄影问题（如轻微噪点）只能作为次要参考，不能喧宾夺主。

请只输出合法 JSON（不要 markdown、不要多余文字）：
{{
  "dimensions": [
    {{"name": "维度名", "weight": 0-100, "score": 0-100, "reason": "画面依据/理由"}}
  ],
  "overall_score": 0-100,
  "verdict": "推荐 / 可选 / 淘汰",
  "summary": "一句话结论：是否符合用户标准，为什么",
  "strengths": ["符合点1", "符合点2"],
  "weaknesses": ["不符合/不足1", "不符合/不足2"],
  "suggestion": "若要让这张更符合用户标准，建议怎么改/怎么拍",
  "best_for": "符合用户需求的用途（或'不太符合'）"
}}
只评画面实际内容，不猜测、不编造。"""


def _num(v, default: float = 0.0) -> float:
    try:
        x = float(v)
        if x != x:  # NaN
            return default
        return x
    except Exception:
        return default


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _str_list(v, limit: int = 6) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip()[:200] for x in v if str(x).strip()][:limit]
    if isinstance(v, str) and v.strip():
        return [v.strip()[:200]]
    return []


def normalize_result(parsed: dict, preset: dict | None = None) -> dict:
    """把模型输出规整为稳定结构；预设按预设权重加权，自定义按模型给出的权重归一。"""
    raw_dims = parsed.get("dimensions") if isinstance(parsed.get("dimensions"), list) else []
    raw_dims = [d for d in raw_dims if isinstance(d, dict)]
    out_dims: list[dict] = []
    if preset is not None:
        by_key = {str(d.get("key") or "").strip(): d for d in raw_dims}
        acc, wsum = 0.0, 0.0
        for i, d in enumerate(preset["dimensions"]):
            src = by_key.get(d["key"]) or (raw_dims[i] if i < len(raw_dims) else {})
            sc = _clamp(_num(src.get("score"), 60))
            out_dims.append({
                "key": d["key"], "name": d["name"], "weight": d["weight"], "score": round(sc, 1),
                "reason": str(src.get("reason") or "").strip()[:400],
            })
            acc += sc * d["weight"]
            wsum += d["weight"]
        weighted = acc / wsum if wsum else 60.0
        model_overall = _clamp(_num(parsed.get("overall_score"), weighted))
        overall = round(0.8 * weighted + 0.2 * model_overall)
    else:
        dims = []
        for d in raw_dims[:6]:
            name = str(d.get("name") or d.get("key") or "维度").strip()[:40]
            w = max(0.01, _num(d.get("weight"), 1.0))
            sc = _clamp(_num(d.get("score"), 60))
            dims.append({"name": name, "weight": w, "score": round(sc, 1),
                         "reason": str(d.get("reason") or "").strip()[:400]})
        if dims:
            wsum = sum(d["weight"] for d in dims)
            for d in dims:
                d["weight"] = round(d["weight"] / wsum * 100)
            weighted = sum(d["score"] * d["weight"] for d in dims) / max(1e-6, sum(d["weight"] for d in dims))
            model_overall = _clamp(_num(parsed.get("overall_score"), weighted))
            overall = round(0.85 * weighted + 0.15 * model_overall)
            out_dims = dims
        else:
            overall = round(_clamp(_num(parsed.get("overall_score"), 60)))
    overall = int(round(_clamp(overall)))
    verdict = "推荐" if overall >= RECOMMEND_MIN else ("可选" if overall >= OK_MIN else "淘汰")
    return {
        "dimensions": out_dims,
        "weighted_score": round(weighted, 1) if out_dims else overall,
        "overall_score": overall,
        "verdict": verdict,
        "model_verdict": str(parsed.get("verdict") or "").strip()[:20],
        "summary": str(parsed.get("summary") or "").strip()[:300],
        "strengths": _str_list(parsed.get("strengths")),
        "weaknesses": _str_list(parsed.get("weaknesses")),
        "suggestion": str(parsed.get("suggestion") or "").strip()[:400],
        "best_for": str(parsed.get("best_for") or "").strip()[:120],
    }


def evaluate_asset(asset: dict, preset_id: str, prompt_text: str | None = None) -> dict[str, Any]:
    """对单张资产按专题预设或自定义自然语言标准评估（同步调用视觉模型，由任务队列驱动）。"""
    from pathlib import Path
    path = Path(asset.get("path", ""))
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    custom = preset_id == "custom"
    preset = None if custom else get_preset(preset_id)
    if custom:
        if not (prompt_text or "").strip():
            raise ValueError("自定义标准不能为空")
        sys_prompt = "你是严谨、经验丰富的摄影评委，完全按用户给定的筛选标准评审，只依据画面实际内容，只输出合法 JSON。"
        user_prompt = build_custom_prompt(prompt_text)
    else:
        if preset is None:
            raise ValueError(f"未知的专题预设: {preset_id}")
        sys_prompt = SYSTEM_PROMPT
        user_prompt = build_preset_prompt(preset)
    parsed = models_client.chat_json(path, sys_prompt, user_prompt, max_tokens=1300, timeout=300)
    if not isinstance(parsed, dict):
        raise RuntimeError("模型未返回可解析的 JSON 结果")
    res = normalize_result(parsed, preset)
    res["preset_id"] = preset_id
    res["preset_name"] = "自定义标准" if custom else preset["name"]
    res["custom"] = custom
    res["prompt_text"] = (prompt_text or "").strip() if custom else ""
    res["evaluated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return res
