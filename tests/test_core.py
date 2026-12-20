# -*- coding: utf-8 -*-
"""核心单测（无模型 / 无 GPU / 不触碰真实数据；stdlib unittest）。

运行：python -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="shotsage_test_"))
os.environ["SHOTSAGE_DATA_DIR"] = str(_TMP / "data")
os.environ["SHOTSAGE_LOGS_DIR"] = str(_TMP / "logs")
os.environ["SHOTSAGE_MODELS_DIR"] = str(_TMP / "models")
os.environ["SHOTSAGE_LLAMA_DIR"] = str(_TMP / "llama")

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import appdb, config, media, presets  # noqa: E402


class BaseTempDB(unittest.TestCase):
    def setUp(self):
        self._dir = Path(tempfile.mkdtemp(prefix="sg_db_"))
        self._old_db = appdb.DB_PATH
        self._old_ready = appdb._SCHEMA_READY
        appdb.DB_PATH = self._dir / "test.db"
        appdb._SCHEMA_READY = False

    def tearDown(self):
        appdb.DB_PATH = self._old_db
        appdb._SCHEMA_READY = self._old_ready


class TestConfigEnv(unittest.TestCase):
    def test_env_override_applied(self):
        self.assertEqual(Path(os.environ["SHOTSAGE_DATA_DIR"]), config.DATA_DIR)
        self.assertTrue(config.DATA_DIR.exists())
        self.assertEqual(Path(os.environ["SHOTSAGE_MODELS_DIR"]), config.MODELS_DIR)
        self.assertEqual(Path(os.environ["SHOTSAGE_LLAMA_DIR"]), config.LLAMA_DIR)


class TestGalleryData(BaseTempDB):
    def _seed(self, n=60):
        base = 1766000000.0
        for i in range(n):
            ts = base - i * 86400 * 11
            appdb.meta_upsert({
                "asset_id": f"a{i:03d}", "path": f"C:/demo/IMG{i:03d}.JPG", "filename": f"IMG{i:03d}.JPG",
                "mtime": ts, "size": 1000 + i, "width": 4000, "height": 3000,
                "scene": "湖边日落" if i % 2 == 0 else "城市夜景",
                "description": "湖面 树林 晚霞" if i % 2 == 0 else "高楼 街道 灯光",
                "objects": ["树林", "湖面"] if i % 2 == 0 else ["高楼", "灯光"],
                "text_content": "", "tags": ["风景", "自然"] if i % 2 == 0 else ["城市", "夜景"],
                "model": "qwen2.5-vl-7b", "prompt_version": "v3", "indexed_at": "2026-12-19T00:00:00",
            }, taken_at=ts, taken_src="exif")

    def test_pagination_no_overlap_and_sorts(self):
        self._seed()
        p1, total = appdb.meta_list(limit=36, offset=0, sort="taken_desc")
        p2, _ = appdb.meta_list(limit=36, offset=36, sort="taken_desc")
        self.assertEqual(total, 60)
        self.assertEqual(len(p1), 36)
        self.assertEqual(len(p2), 24)
        ids = [x["asset_id"] for x in p1 + p2]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(p1[i]["taken_at"] >= p1[i + 1]["taken_at"] for i in range(len(p1) - 1)))
        name_rows, _ = appdb.meta_list(limit=5, sort="name_asc")
        self.assertEqual([x["filename"] for x in name_rows], sorted(x["filename"] for x in name_rows))
        asc, _ = appdb.meta_list(limit=1, sort="taken_asc")
        self.assertEqual(asc[0]["asset_id"], "a059")

    def test_quality_filter_and_quality_sort(self):
        self._seed(10)
        appdb.quality_save("a000", {"overall_score": 88, "grade": "A", "verdict": "好片", "summary": "好"}, "标准")
        appdb.quality_save("a001", {"overall_score": 55, "grade": "D", "verdict": "废片", "summary": "差"}, "标准")
        rows, total = appdb.meta_list(quality="好片")
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["asset_id"], "a000")
        self.assertEqual(rows[0]["quality"]["verdict"], "好片")
        self.assertEqual(appdb.meta_list(quality="none")[1], 8)
        top, _ = appdb.meta_list(limit=2, sort="quality_desc")
        self.assertEqual(top[0]["asset_id"], "a000")
        self.assertEqual(top[1]["asset_id"], "a001")

    def test_timeline_month_filter_and_keyword(self):
        self._seed(20)
        tl = appdb.timeline()
        self.assertTrue(tl)
        self.assertEqual(sum(b["count"] for b in tl), 20)
        ym = tl[0]["ym"]
        rows, total = appdb.meta_list(year_month=ym)
        self.assertGreaterEqual(total, 1)
        self.assertTrue(all(time.strftime("%Y-%m", time.localtime(x["taken_at"])) == ym for x in rows))
        # 短词（2 字）LIKE 兜底 + 长词 FTS5
        ids_short = appdb.keyword_match_ids("湖边", limit=50)
        self.assertEqual(len(ids_short), 10)
        ids_long = appdb.keyword_match_ids("城市夜景", limit=50)
        self.assertEqual(len(ids_long), 10)
        self.assertEqual(appdb.meta_list(q="湖边")[1], 10)

    def test_meta_get_delete_and_sync(self):
        self._seed(5)
        a = appdb.meta_get("a001")
        self.assertIsNotNone(a)
        self.assertIsInstance(a["tags"], list)
        appdb.meta_delete(["a001"])
        self.assertIsNone(appdb.meta_get("a001"))
        self.assertNotIn("a001", appdb.keyword_match_ids("城市夜景", limit=20))
        # sync_meta_rows：补齐缺失 + 清理多余
        rows = [
            {"asset_id": "s1", "path": "C:/demo/s1.JPG", "filename": "s1.JPG", "mtime": 1766000000.0,
             "size": 1, "width": 10, "height": 10, "scene": "测试", "description": "同步测试", "objects": "[]",
             "text_content": "", "tags": "[]", "model": "m", "prompt_version": "v3", "indexed_at": "2026-12-19T00:00:00"},
        ]
        appdb.sync_meta_rows(rows)
        self.assertEqual(appdb.meta_count(), 1)
        self.assertEqual(appdb.meta_get("s1")["filename"], "s1.JPG")
        self.assertEqual(appdb.meta_get("s1")["taken_src"], "mtime")  # 文件不存在 → 回退 mtime

    def test_preset_sessions_and_results(self):
        self._seed(5)
        sess = {"id": "sess1", "name": "测试评审", "preset_id": "landscape", "preset_name": "风光摄影",
                "preset_icon": "🏞️", "prompt_text": "", "asset_ids": ["a000", "a001"],
                "status": "queued", "total": 2, "done": 0, "failed": 0,
                "created_at": time.time(), "finished_at": None, "error": ""}
        appdb.preset_session_create(sess)
        res = presets.normalize_result({
            "dimensions": [{"key": d["key"], "score": 84 if i % 2 == 0 else 76, "reason": "证据"} for i, d in enumerate(presets.get_preset("landscape")["dimensions"])],
            "overall_score": 80, "summary": "不错", "strengths": ["光线"], "weaknesses": ["主体弱"], "suggestion": "可裁切", "best_for": "壁纸",
        }, presets.get_preset("landscape"))
        appdb.preset_result_save("sess1", "a000", res["overall_score"], res["verdict"], res)
        appdb.preset_result_save("sess1", "a001", 55, "淘汰", {"overall_score": 55, "verdict": "淘汰"})
        appdb.preset_session_update("sess1", status="done", done=2, finished_at=time.time())
        s = appdb.preset_session_get("sess1")
        self.assertEqual(s["status"], "done")
        self.assertEqual(s["asset_count"], 2)
        items, total = appdb.preset_results_session("sess1")
        self.assertEqual(total, 2)
        self.assertGreaterEqual(items[0]["preset_score"], items[1]["preset_score"])
        self.assertEqual(items[0]["quality"], None)  # 原质量评估独立，未写不串
        hist = appdb.preset_results_asset("a000")
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["preset_name"], "风光摄影")
        appdb.preset_session_delete("sess1")
        self.assertEqual(appdb.preset_sessions_list(), [])
        self.assertEqual(appdb.preset_results_asset("a000"), [])


class TestPresets(unittest.TestCase):
    def test_catalog_weights(self):
        ps = presets.list_presets()
        self.assertEqual(len(ps), 8)
        ids = [p["id"] for p in ps]
        self.assertEqual(len(ids), len(set(ids)))
        for p in ps:
            self.assertEqual(len(p["dimensions"]), 6)
            self.assertEqual(sum(d["weight"] for d in p["dimensions"]), 100, p["id"])

    def test_normalize_preset_and_verdicts(self):
        p = presets.get_preset("portrait")
        out = presets.normalize_result({
            "dimensions": [{"key": d["key"], "score": 95 if i == 0 else 70, "reason": "r"} for i, d in enumerate(p["dimensions"])],
            "overall_score": 80, "summary": "s",
        }, p)
        self.assertEqual(len(out["dimensions"]), 6)
        self.assertIn(out["verdict"], ("推荐", "可选", "淘汰"))
        hi = presets.normalize_result({"dimensions": [{"key": d["key"], "score": 95, "reason": "r"} for d in p["dimensions"]], "overall_score": 92}, p)
        self.assertEqual(hi["verdict"], "推荐")
        lo = presets.normalize_result({"dimensions": [{"key": d["key"], "score": 45, "reason": "r"} for d in p["dimensions"]], "overall_score": 40}, p)
        self.assertEqual(lo["verdict"], "淘汰")

    def test_normalize_custom_weights(self):
        out = presets.normalize_result({
            "dimensions": [
                {"name": "构图", "weight": 50, "score": 90, "reason": "a"},
                {"name": "光线", "weight": 30, "score": 80, "reason": "b"},
                {"name": "画质", "weight": 20, "score": 70, "reason": "c"},
            ],
            "overall_score": 80, "summary": "符合", "verdict": "推荐",
        }, None)
        self.assertEqual([d["weight"] for d in out["dimensions"]], [50, 30, 20])
        self.assertEqual(out["dimensions"][0]["score"], 90)
        self.assertTrue(80 <= out["overall_score"] <= 90)
        self.assertEqual(out["verdict"], "推荐")
        # 未写权重时自动归一
        out2 = presets.normalize_result({"dimensions": [{"name": "A", "score": 60}, {"name": "B", "score": 80}], "overall_score": 70}, None)
        self.assertEqual(sum(d["weight"] for d in out2["dimensions"]), 100)

    def test_prompt_builders(self):
        p = presets.get_preset("wildlife")
        pr = presets.build_preset_prompt(p)
        self.assertIn("眼部合焦与眼神光", pr)
        self.assertIn("dimensions", pr)
        cp = presets.build_custom_prompt("构图 50% 光线 50%，不要闭眼")
        self.assertIn("构图 50% 光线 50%，不要闭眼", cp)
        self.assertIn("用户标准", cp)


class TestMediaHelpers(unittest.TestCase):
    def test_taken_timestamp_exif_and_fallback(self):
        from PIL import Image
        d = Path(tempfile.mkdtemp(prefix="sg_img_"))
        exif = Image.Exif()
        exif[36867] = "2026:05:01 12:30:00"
        p1 = d / "exif.jpg"
        Image.new("RGB", (40, 20), (120, 160, 200)).save(p1, exif=exif)
        ts, src = media.get_taken_timestamp(p1, 12345.0)
        self.assertEqual(src, "exif")
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)), "2026-05-01 12:30")
        p2 = d / "plain.jpg"
        Image.new("RGB", (40, 20), (120, 160, 200)).save(p2)
        ts2, src2 = media.get_taken_timestamp(p2, 12345.0)
        self.assertEqual(src2, "mtime")
        self.assertEqual(ts2, 12345.0)

    def test_orientation_helpers(self):
        from PIL import Image, ImageOps
        d = Path(tempfile.mkdtemp(prefix="sg_rot_"))
        exif = Image.Exif()
        exif[274] = 6  # 顺时针 90°
        p = d / "portrait_meta.jpg"
        Image.new("RGB", (60, 30), (90, 90, 90)).save(p, exif=exif)
        self.assertTrue(media.need_orientation_fix(p))
        out = media.open_image_rgb(p, max_side=480)
        self.assertEqual(out.size, (30, 60))  # 已按 EXIF 转成竖图
        p2 = d / "normal.jpg"
        Image.new("RGB", (60, 30), (90, 90, 90)).save(p2)
        self.assertFalse(media.need_orientation_fix(p2))
        self.assertEqual(media.open_image_rgb(p2).size, (60, 30))


class TestModelSetup(unittest.TestCase):
    def setUp(self):
        from app import model_setup
        self.ms = model_setup
        self._tmp = Path(tempfile.mkdtemp(prefix="sg_setup_"))
        self._old_manifest_env = os.environ.get("SHOTSAGE_MODEL_MANIFEST")
        self._old_models_dir = config.MODELS_DIR
        self._old_cache = model_setup._MANIFEST_CACHE
        payload = b"shotsage-toy-model-payload-0123456789"
        self.payload = payload
        manifest = {
            "sources": [{"id": "local", "name": "本地", "desc": ""}],
            "models": [{
                "id": "toy", "name": "Toy Model", "role": "test", "license": "MIT",
                "target_dir": "toy", "require_consent": True,
                "files": [{"name": "toy.bin", "size": len(payload),
                           "sha256": hashlib.sha256(payload).hexdigest(), "urls": {}}],
            }],
        }
        self.mp = self._tmp / "manifest.json"
        self.mp.write_text(json.dumps(manifest), encoding="utf-8")
        os.environ["SHOTSAGE_MODEL_MANIFEST"] = str(self.mp)
        config.MODELS_DIR = self._tmp / "models"
        config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        model_setup._MANIFEST_CACHE = None
        model_setup._TASK = None
        model_setup._CANCEL.clear()

    def tearDown(self):
        import shutil
        if self._old_manifest_env is None:
            os.environ.pop("SHOTSAGE_MODEL_MANIFEST", None)
        else:
            os.environ["SHOTSAGE_MODEL_MANIFEST"] = self._old_manifest_env
        config.MODELS_DIR = self._old_models_dir
        self.ms._MANIFEST_CACHE = self._old_cache
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _wait_done(self, timeout=8):
        t0 = time.time()
        while time.time() - t0 < timeout:
            t = self.ms.task_snapshot()
            if t and not t.get("running"):
                return t
            time.sleep(0.05)
        raise TimeoutError("model setup task did not finish")

    def test_status_detects_missing(self):
        st = self.ms.setup_status()
        self.assertFalse(st["ready"])
        self.assertEqual(st["missing_files"], 1)
        self.assertFalse(st["models"][0]["files"][0]["ok"])
        self.assertFalse(self.ms.models_present())

    def test_requires_license_consent(self):
        r = self.ms.start_task("local", source_dir=str(self._tmp), accept_license=False)
        self.assertFalse(r["ok"])
        self.assertIn("许可", r["error"])

    def test_custom_http_source_download(self):
        import functools
        import http.server
        import threading
        srv_dir = self._tmp / "srv"
        (srv_dir / "toy").mkdir(parents=True)
        (srv_dir / "toy" / "toy.bin").write_bytes(self.payload)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(srv_dir))
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            r = self.ms.start_task("custom", base_url=base, accept_license=True)
            self.assertTrue(r["ok"], r)
            t = self._wait_done()
            self.assertEqual(t["status"], "done", t)
            self.assertTrue(self.ms.models_present())
            self.assertTrue((config.MODELS_DIR / "toy" / "toy.bin").exists())
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_local_import_and_hash_failure(self):
        src = self._tmp / "src" / "toy"
        src.mkdir(parents=True)
        (src / "toy.bin").write_bytes(self.payload)
        r = self.ms.start_task("local", source_dir=str(self._tmp / "src"), accept_license=True)
        self.assertTrue(r["ok"], r)
        t = self._wait_done()
        self.assertEqual(t["status"], "done", t)
        self.assertTrue(self.ms.models_present())
        self.assertTrue(self.ms.setup_status()["ready"])
        # 删除后放一个同大小但内容错误的文件 → 校验失败且不落位
        dest = config.MODELS_DIR / "toy" / "toy.bin"
        dest.unlink()
        bad = self._tmp / "bad" / "toy"
        bad.mkdir(parents=True)
        (bad / "toy.bin").write_bytes(b"X" * len(self.payload))
        r2 = self.ms.start_task("local", source_dir=str(self._tmp / "bad"), accept_license=True)
        self.assertTrue(r2["ok"], r2)
        t2 = self._wait_done()
        self.assertEqual(t2["status"], "error")
        self.assertIn("校验", t2.get("error", ""))
        self.assertFalse(dest.exists())
        self.assertFalse(self.ms.models_present())


if __name__ == "__main__":
    unittest.main()
