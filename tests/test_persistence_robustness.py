"""本地数据容错：设置编码损坏、任务 JSON 字段类型异常时仍能启动。"""

from lumistdo.app_settings import AppSettings
from lumistdo.task_store import TaskStore


def test_non_utf8_settings_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_bytes(b'\xff\xfe{"bg_color": "#ffffff", "language": "zh"}')
    loaded = AppSettings.load(path)
    assert loaded.bg_color == AppSettings().bg_color
    assert loaded.language == "zh"


def test_task_store_skips_wrong_types_and_duplicate_ids(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(
        '[null, 7, ["id", "list"], {"text": "missing id"},'
        ' {"id": [], "text": "unhashable id"}, {"id": "x", "text": 5},'
        ' {"id": "y", "text": "wrong text type"},'
        ' {"id": "d", "text": "duplicate"}, {"id": "d", "text": "again"},'
        ' {"id": "t", "text": "bad timestamp", "created_at": 123},'
        ' {"id": "c", "text": "bad completed", "completed": "yes"},'
        ' {"id": "ok", "text": "好任务"},'
        ' {"id": "done", "text": "已完成", "completed": true,'
        ' "completed_at": "2026-10-05T12:00:00"}]',
        encoding="utf-8",
    )
    store = TaskStore(path)
    assert [(task.id, task.text) for task in store.tasks] == [
        ("y", "wrong text type"),
        ("d", "duplicate"),
        ("ok", "好任务"),
        ("done", "已完成"),
    ]
    assert store.completed_tasks()[0].id == "done"
