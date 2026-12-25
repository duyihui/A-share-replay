import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi import HTTPException
import journals as j


class Accounts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(j, "db", Path(temp.name)/"test.sqlite")
        db.start()
        self.addCleanup(db.stop)
        self.data = j.Journal(fills=[],notes=[],scores={})

    def create(self,name):
        return j.create(j.Create(name=name,journal=self.data))["id"]

    def test_accounts_and_conflict(self):
        a,b = self.create("一"),self.create("二")
        self.assertEqual(len(j.accounts()),2)
        old = j.read(a)
        self.data.notes.append(j.Note(day="2026-12-21",at=36000,code="",name="",text="记录"))
        self.assertEqual(j.save(a,1,self.data)["revision"],2)
        with self.assertRaises(HTTPException) as err:
            j.save(a,1,old["journal"])
        self.assertEqual(err.exception.status_code,409)
        self.assertEqual(j.read(a)["journal"].notes[0].text,"记录")
        self.assertEqual(j.read(b)["journal"].notes,[])

    def test_duplicate_name(self):
        self.create("测试")
        with self.assertRaises(HTTPException):
            self.create(" 测试 ")
        self.assertEqual(len(j.accounts()),1)
