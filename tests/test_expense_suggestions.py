import sqlite3
import unittest
from unittest.mock import patch

import db_manager


class ExpenseSuggestionsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE expenses (
            id INTEGER PRIMARY KEY, 日期 TEXT, 品名 TEXT, 分类 TEXT, 目标账户 TEXT, 实际金额 REAL
        )""")
        self.db.executemany("INSERT INTO expenses VALUES (NULL, ?, ?, ?, ?, ?)", [
            ("2026-01-05", "冰美式", "饮食", "A", 10),
            ("2026-01-01", "美式", "饮食", "B", 12),
            ("2026-01-02", "美式", "饮食", "B", 12),
            ("2026-01-03", "美式", "饮食", "B", 15),
            ("2026-01-04", "美式", "饮食", "C", 12),
            ("2026-01-06", "100%_Milk", "日用", None, 0),
        ])

    def search(self, text):
        with patch.object(db_manager, "get_db", return_value=self.db):
            return db_manager.expense_suggestions(text)

    def test_order_and_distinct_combinations(self):
        rows = self.search(" 美式 ")
        self.assertEqual([(r["目标账户"], r["实际金额"]) for r in rows],
                         [("B", 12), ("C", 12), ("B", 15), ("A", 10)])

    def test_literal_and_case_insensitive(self):
        self.assertEqual(self.search("%_milk"), [
            {"品名": "100%_Milk", "分类": "日用", "目标账户": "", "实际金额": 0}
        ])

    def test_empty_and_limit(self):
        self.assertEqual(self.search(" "), [])
        self.db.executemany("INSERT INTO expenses (品名) VALUES (?)",
                            [(f"面包{i}",) for i in range(12)])
        self.assertEqual(len(self.search("面包")), 8)
