import unittest

from reviewdesk import review_grounding as rg, review_iteration


class TestGrounding(unittest.TestCase):
    def test_specific_control_across_pages(self):
        source = {
            1: "Only the post-cycle impedance of this sample is discussed here.",
            7: "In the impedance test the pristine sample was measured under the same pressure.",
            8: "References\nWithout an uncycled control sample, impedance is unclear.",
        }
        finding = dict(comment="Without an uncycled control sample, impedance is unclear.",
                       page=1,quote=source[1],kind="core",index=0)
        coverage = {}
        rg.prepare(source,[finding],[finding],coverage)
        self.assertEqual(finding["source_hits"],[dict(page=7,text=source[7])])
        batch = dict(passages=[])
        rg.attach(batch,0,coverage)
        self.assertEqual(batch["passages"],finding["source_hits"])
        self.assertNotIn("local_math",batch)

    def test_energy_units_and_two_rates(self):
        source = {5:"At 30 g the cell delivered 1500 mAh and 3 V, equivalent to 150 Wh/kg. "
                  "At the slower rate it delivered 1.8 Ah and 3000 mV giving 180 Wh/kg."}
        rows=rg.calculations(source)
        self.assertEqual([r["value"] for r in rows],["150","180"])
        for row in rows:
            self.assertEqual(row["deviation"],"0")
            self.assertIn(row["quote"],source[5])

    def test_no_cross_page_or_ambiguous_mass(self):
        self.assertFalse(rg.calculations({1:"The cell weighed 40 g.",2:"2 Ah and 3.6 V gave 180 Wh/kg."}))
        self.assertFalse(rg.calculations({1:"Cells of 40 g or 45 g gave 2 Ah and 3.6 V and 180 Wh/kg."}))
        self.assertFalse(rg.calculations({1:"At >40 g we observed 2 Ah and 3.6 V and 180 Wh/kg."}))
        self.assertFalse(rg.calculations({1:"At 0 g we observed 2 Ah and 3.6 V and 180 Wh/kg."}))
        self.assertFalse(rg.calculations({1:"At 4 mg/cm² we observed 2 Ah and 3.6 V and 180 Wh/kg."}))

    def test_mass_fraction_includes_second_component(self):
        text="Mixed at a mass ratio of 2:1 with the additive at 25 wt% relative to the first component."
        rows=rg.calculations({3:text})
        self.assertEqual(len(rows),1)
        self.assertAlmostEqual(float(rows[0]["value"]),100/7)
        self.assertIn("假设",rows[0]["assumption_zh"])
        self.assertFalse(rg.calculations({3:text.replace("2:1","2:1:2")}))
        self.assertFalse(rg.calculations({3:text.split(" relative")[0]}))

    def test_retention_excludes_per_cycle_loss(self):
        text="Initial capacity fell from 180 mAh/g to 150 mAh/g after 100 cycles. Retention implied a loss of 0.3 mAh/g per cycle."
        rows=rg.calculations({5:text})
        self.assertEqual(len(rows),1)
        self.assertAlmostEqual(float(rows[0]["value"]),100*150/180)
        self.assertFalse(rg.calculations({5:text.replace("180 mAh/g","180 mAh")}))

    def test_retrieval_never_uses_reply_or_supplement_when_not_in_source(self):
        src={1:"The reported control was used only for impedance measurements."}
        issues=[dict(kind="core",index=0,comment="No baseline measurement is available.",page=1,quote=src[1])]
        state={}
        rg.prepare(src,issues,issues,state)
        self.assertEqual(state["grounding"]["records"][0]["passages"],[])
        self.assertNotIn("source_hits",issues[0])

    def test_counterargument_used_and_no_new_selection(self):
        issues=[dict(kind="core",comment="The origin of the effect remains uncertain.",
                     priority_check=dict(basis="supported",premise="grounded",impact="central"),
                     impact="central",recommended=True) for _ in range(5)]
        issues[4]["recommended"]=False
        issues[2]["priority_check"]["premise"]="open"
        coverage=dict(grounding=dict(records=[],order=[],calculations=[]),opposition=dict(records=[
            dict(index=i,outcome=o) for i,o in enumerate(["conflict","overreach","survives","survives"])]))
        selected=issues[:4]
        rg.reorder(issues,selected,coverage)
        self.assertIs(selected[0],issues[3])
        self.assertIs(selected[-1],issues[0])
        self.assertFalse(issues[4]["recommended"])
        self.assertEqual([r["rank"] for r in coverage["grounding"]["order"]],list(range(4)))
        self.assertEqual([i["recommendation_rank"] for i in selected],list(range(4)))
        self.assertEqual([r["previous"] for r in coverage["grounding"]["order"]],[3,1,2,0])

    def test_no_changes_without_grounding(self):
        issues=[dict(kind="core",recommendation_rank=2)]
        rg.reorder(issues,issues,{})
        self.assertEqual(issues[0]["recommendation_rank"],2)

    def test_remove_generation_limits_only_from_new_output(self):
        text = "请说明（研究问题2，限90字以内）。"
        notes = [dict(comment_zh=text, comment=text, quote=text),
                 dict(comment_zh=text,source="manual"),dict(comment_zh="参考文献有误（第3页）。")]
        rg.clean_draft(notes)
        self.assertEqual(notes[0]["comment_zh"],"请说明。")
        self.assertEqual(notes[0]["comment"],"请说明。")
        self.assertEqual(notes[0]["quote"],text)
        self.assertEqual(notes[1]["comment_zh"],text)
        self.assertEqual(notes[2]["comment_zh"],"参考文献有误（第3页）。")

    def test_open_premise_prevents_unqualified_support(self):
        source={1:"The impedance data were measured using the same test device in all runs.",
                2:"The sample mass was reported as the average over all three cells."}
        items=[dict(verified=True,kind="core",audit_status="keep",page=k,quote=q,comment=q)
               for k,q in source.items()]
        state={"grounding":dict(records=[],calculations=[])}
        class Client:
            def complete(self,payload,**kw):
                return {"checks":[dict(id="F1",basis="supported",premise="open",
                                       impact="central",axis="design",page=1,quote=source[1],
                                       reason_zh="证据仅能确认设备相同。")]}
        review_iteration.revisit(Client(),[dict(index=i)for i in range(2)],items,{},source,state,{},lambda x:None)
        self.assertEqual(items[0]["priority_check"]["basis"],"conditional")
        self.assertNotIn("priority_check",items[1])

