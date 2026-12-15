"""Shared SQLite writes. Callers own the transaction."""
import json
import threading
from pathlib import Path

import analyze
import logger

COLUMNS = dict(date="日期", time="时间", type="交易类型", category="分类", name="品名",
               amount="实际金额", account="支付账户", merchant="目标账户", status="结算状态", note="备注")
CACHE = Path(__file__).parent / "static" / "expense_data.json"
_refresh_lock = threading.Lock()


def migrate(cursor):
    if "结算状态" not in {row[1] for row in cursor.execute("PRAGMA table_info(expenses)")}:
        cursor.execute("ALTER TABLE expenses ADD COLUMN 结算状态 TEXT DEFAULT '已结算'")
    cursor.execute("""CREATE TABLE IF NOT EXISTS expense_requests(
        key_id INTEGER, request_id TEXT, fingerprint TEXT, result TEXT,
        PRIMARY KEY(key_id, request_id))""")


def save(cursor, values, item_id=None):
    if not values or not values.keys() <= set(COLUMNS.values()):
        raise ValueError("无效账单字段")
    if item_id is None:
        sql = f"INSERT INTO expenses ({','.join(values)}) VALUES ({','.join('?' for _ in values)})"
        return cursor.execute(sql, tuple(values.values())).lastrowid
    fields = ",".join(f"{field}=?" for field in values)
    return cursor.execute(f"UPDATE expenses SET {fields} WHERE id=?", (*values.values(), item_id)).rowcount


def refresh(db_path, *dates):
    # Commit first. An analysis failure must never turn a successful write into a retry.
    with _refresh_lock:
        for month in {d[:7] for d in dates} | {None}:
            try:
                year, number = map(int, month.split("-")) if month else (None, None)
                path = Path(analyze.build_month_json_path(str(CACHE), year, number)) if month else CACHE
                budget = analyze.DEFAULT_MONTHLY_BUDGET
                if path.exists():
                    try:
                        budget = json.loads(path.read_text(encoding="utf8"))["budget"]["monthly_budget"]
                    except (KeyError, ValueError, TypeError):
                        pass
                data = analyze.run_analysis_from_db(db_path=db_path, monthly_budget=budget,
                                                    year=year, month=number, json_path=str(path))
                if data is None:
                    path.unlink(missing_ok=True)
            except Exception as exc:
                logger.log(f"账单已保存，分析刷新失败 {month}: {exc}", op_type="ERROR")
