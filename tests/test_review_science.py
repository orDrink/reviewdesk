import unittest
from reviewdesk import review_science as s, review_discovery, workflow


def fixture():
    return dict(kind="core",verified=True,audit_status="keep",impact="material",
                comment_en="Compare impedance under equal loading.", recommended=False,
                priority_check=dict(action="essential",premise="grounded",basis="supported",
                                    impact="central",test_en="under equal loading"))


class Decisions(unittest.TestCase):
    def test_copy_only_and_anonymous(self):
        row=dict(id="F1",action="essential",test_en="invented test stage")
        self.assertNotIn("test_en",s.ballot(row,fixture()["comment_en"],{}))
        self.assertEqual(s.ballot(dict(row,action="overlap",overlap_with="F1"),"",{"F1":7}),{})
        issues=[fixture(),fixture()]
        issues[0]["priority_check"]["action"]="overlap"
        payload={"instruction":"","evidence":[dict(second_check={"overlap_index":1})]}
        s.freeze(issues,[1,0],{"grounding":{}},payload)
        self.assertEqual(payload["scientific_priorities"],[0])
        self.assertNotIn("overlap_index",payload["evidence"][0]["second_check"])

    def test_hold_and_veto(self):
        for key in ("requires_check","ocr_quote","manual_check","contradicted","editor_hold"):
            self.assertFalse(s._strong(dict(fixture(),**{key:True})))
        for key,val in (("basis","conditional"),("premise","open"),("premise","false"),
                        ("impact","local"),("test_en","unsupported test phrase")):
            item=fixture()
            item["priority_check"][key]=val
            self.assertFalse(s._strong(item))
        c={"grounding":{}}
        items=[fixture()]
        s.freeze(items,[0],c,dict(instruction="",evidence=[]))
        self.assertEqual(s.assemble(items,[],[],c),[])
        items[0]["contradicted"]=True
        self.assertEqual(s.assemble(items,[dict(index=0)],[],c),[])

    def test_restore_with_limit_and_record_later_hold(self):
        items=[fixture()for _ in range(8)]
        for x in items[:7]:
            x["priority_check"]["action"]="useful"
        c={"grounding":{}}
        ids=list(range(8))
        rows=[dict(index=i) for i in ids]
        s.freeze(items,ids,c,dict(instruction="",evidence=rows))
        picked=s.assemble(items,rows,ids[:7],c)
        sel=workflow._recommend_issues(items,rows,picked)
        self.assertEqual(len(sel),7)
        self.assertTrue(items[-1]["recommended"])
        items[-1].update(manual_check="有反证",recommended=False)
        review_discovery.trace(items,c,8)
        s.finish(items,c)
        result=c["science_review"]
        self.assertEqual(result["restored"],[7])
        self.assertEqual(result["retained"],0)
        self.assertEqual(result["records"][-1]["status"],"guard")
        self.assertFalse(items[-1].get("science_reserve"))

    def test_reserve_and_wording(self):
        items=[fixture(),fixture()]
        c={"grounding":{}}
        s.freeze(items,[1,0],c,dict(instruction="",evidence=[]))
        items[1].update(recommended=True,comment_en="Needs discussion.")
        review_discovery.trace(items,c,2)
        s.finish(items,c)
        self.assertTrue(items[0]["science_reserve"])
        self.assertTrue(c["science_review"]["records"][1]["wording_changed"])

