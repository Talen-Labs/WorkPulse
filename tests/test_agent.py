"""Unit tests for WorkPulse cross-platform agent: doc extraction, local queue, 24h cleanup."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.common.doc_extract import inspect_file
from agent.common.local_store import LocalStore
from agent.common.redaction import redact_text


def _make_sample_pptx(path: Path) -> None:
    slide1 = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Q4客户方案汇报</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    slide2 = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>成本下降 40% 电话 13900001111</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", slide1)
        zf.writestr("ppt/slides/slide2.xml", slide2)


def _make_sample_docx(path: Path) -> None:
    doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>双十二营销策划文档第一段</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc)


def _make_sample_xlsx(path: Path) -> None:
    shared = '<?xml version="1.0"?><sst><si><t>营收合计</t></si></sst>'
    sheet = (
        '<?xml version="1.0"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>98000</v></c></row></sheetData>'
        "</worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)


class AgentTestCase(unittest.TestCase):
    def test_office_and_media_extraction(self):
        with tempfile.TemporaryDirectory(prefix="wp-doc-") as tmp:
            root = Path(tmp)
            pptx = root / "demo.pptx"
            _make_sample_pptx(pptx)
            info_ppt = inspect_file(pptx)
            self.assertTrue(info_ppt["extracted_ok"])
            self.assertEqual(info_ppt["slide_count"], 2)
            self.assertIn("Q4客户方案汇报", info_ppt["text"])
            self.assertNotIn("13900001111", info_ppt["text"])

            docx = root / "plan.docx"
            _make_sample_docx(docx)
            info_doc = inspect_file(docx)
            self.assertTrue(info_doc["extracted_ok"])
            self.assertEqual(info_doc["paragraph_count"], 1)
            self.assertIn("双十二营销策划", info_doc["text"])

            xlsx = root / "budget.xlsx"
            _make_sample_xlsx(xlsx)
            info_xls = inspect_file(xlsx)
            self.assertTrue(info_xls["extracted_ok"])
            self.assertEqual(info_xls["sheet_count"], 1)
            self.assertIn("98000", info_xls["text"])

            mp4 = root / "成片导出.mp4"
            mp4.write_bytes(b"\x00\x00\x00\x20ftypmp42" + b"0" * 512)
            info_mp4 = inspect_file(mp4)
            self.assertTrue(info_mp4["is_media_or_archive"])
            self.assertEqual(info_mp4["text"], "")
            self.assertEqual(info_mp4["size_bytes"], 524)

    def test_local_store_queue_and_24h_cleanup(self):
        with tempfile.TemporaryDirectory(prefix="wp-store-") as tmp:
            home = Path(tmp)
            store = LocalStore(home)
            shot_dir = store.screenshots_root / "2026-11-27"
            shot_dir.mkdir(parents=True)
            old_jpg = shot_dir / "old.jpg"
            new_jpg = shot_dir / "new.jpg"
            old_jpg.write_bytes(b"fakejpg")
            new_jpg.write_bytes(b"fakejpg2")

            # Add screen event and simulate 25h age on old.jpg
            store.add_event("screen", {"app": "Keynote", "screenshot": str(old_jpg), "text": "识别到文字内容"})
            store.conn.execute("UPDATE local_screenshots SET created_at=? WHERE path=?", (time.time() - 25 * 3600, str(old_jpg)))
            store.conn.commit()
            store.add_event("screen", {"app": "Keynote", "screenshot": str(new_jpg), "text": "最新画面文字"})

            pending = store.fetch_pending(limit=10)
            self.assertEqual(len(pending), 2)
            # Server payload must NEVER carry screenshot file path or raw bytes
            for item in pending:
                self.assertNotIn("screenshot", item["payload"])

            removed = store.cleanup_screenshots(retention_hours=24.0)
            self.assertEqual(removed, 1)
            self.assertFalse(old_jpg.exists())
            self.assertTrue(new_jpg.exists())

            store.mark_uploaded([pending[0]["local_id"]])
            self.assertEqual(store.pending_count(), 1)
            store.close()

    def test_client_redaction(self):
        self.assertEqual(redact_text("api_key=sk-abcdef1234567890"), "api_key=[已遮去]")


if __name__ == "__main__":
    unittest.main()
