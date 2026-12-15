import datetime as dt
import unittest

from publish_reviewed import build
from scrape import parse_blocks

TODAY = dt.date(2026, 12, 15)

class BlotterTests(unittest.TestCase):
    def test_uses_explicit_arrest_date_not_court_or_birth_date(self):
        src = """Name: Example, Alex
DOB: 01/01/2000
Arrest Date: 12/12/2026 Court Date: 12/02/2026
Age: 32
53a-181 SAMPLE CHARGE CNTS: (1)
"""
        rows = parse_blocks(src, TODAY)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["date"],dt.date(2026,12,12))

    def test_layout_age_and_future_dates(self):
        base = """Adult Arrest Log Press
Name: Example, Alex
Arrest Date: 09:32 Court Date: 12/22/2026 09:00
AGE years old as of Arrest Date
STAMP
2600030001
53a-181 SAMPLE CHARGE CNTS: (1)
"""
        self.assertEqual(len(parse_blocks(base.replace("AGE","26").replace("STAMP","12/14/2026"),TODAY)),1)
        self.assertEqual(parse_blocks(base.replace("AGE","17").replace("STAMP","12/14/2026"),TODAY),[])
        self.assertEqual(parse_blocks(base.replace("AGE","26").replace("STAMP","12/16/2026"),TODAY),[])

    def test_editorial_gate_and_privacy(self):
        row=dict(town="Southington",name="Alex Example",date="2026-12-12",charges=["Example"],
                 source="https://southingtonpolice.org/arrests-log/", private_note="never public")
        self.assertEqual(build([row],{},TODAY)["arrests"],[])
        row.update(status="APPROVED",adult_verified=True)
        result=build([row,row],{},TODAY)["arrests"]
        self.assertEqual(len(result),1)
        self.assertNotIn("private_note",result[0])
        self.assertFalse(build([dict(row,source="https://wrong.example")],{},TODAY)["arrests"])
        self.assertFalse(build([dict(row,date="2026-11-15")],{},TODAY)["arrests"])
        self.assertFalse(build([dict(row,status="WITHDRAWN")],{},TODAY)["arrests"])

if __name__ == "__main__":
    unittest.main()
