import unittest
from reviewdesk import formula_tool as ft, review_physics as p


class Physics(unittest.TestCase):
    def test_exp_dimension_and_value(self):
        r = ft.solve("a^2*nu*exp(-Ea/(kB*T))",
                     "a=0.3 nm\nnu=1e13 Hz\nEa=0.22 eV\nkB=8.617333262e-5 eV/K\nT=298 K", "cm^2/s")
        self.assertAlmostEqual(float(r["value"]), 1.712e-6, delta=1e-8)
        self.assertLess(float(r["sensitivity"]["Ea"]),0)
        for expr in ("exp(x)", "exp(610)", "exp(1,2)", "sqrt(1)", "exp.__call__(2)"):
            with self.assertRaises(ValueError):
                ft.solve(expr,"x=10 s" if "x)" in expr else "","1")

    def test_two_page(self):
        a = dict(page=2,quote="The diffusion length was 2 µm for this film.",value="2",unit="µm")
        b = dict(page=4,quote="The same film exhibited 1 × 10⁻¹⁰ cm²/s.",value="1 × 10⁻¹⁰",unit="cm²/s")
        source = {2:a["quote"],4:b["quote"]}
        plans = [dict(index=0,op="diffusion_time",a=a,b=b,assumption_zh="假设扩散系数不变。")]
        state = dict(records=[dict(index=6,calculations=[])],calculations=[])
        def run():
            p.attach(plans,[6],source,{"grounding":state})
        run()
        self.assertEqual(state["records"][0]["calculations"],[0])
        r = state["calculations"][0]
        self.assertEqual((float(r["value"]),r["second_page"]),(400,4))
        for change in (dict(page=1),dict(unit="m"),dict(value="3"),dict(value="2",page=True)):
            plans[0]["a"] = dict(a,**change)
            run()
        plans[0]["a"]=a
        source[2] = a["quote"]*2
        run()
        self.assertEqual(len(state["calculations"]),1)

    def test_charge_and_resistance(self):
        def op(rule,x,y,u,v):
            return float(p.compute(rule,dict(page=1,quote="",value=x,unit=u),
                                   dict(page=1,quote="",value=y,unit=v))["value"])
        self.assertEqual(op("areal_capacity","2","150","mg/cm²","mAh/g"),.3)
        self.assertEqual(op("ohmic_drop","2","5","mA/cm²","Ω cm²"),10)
        self.assertAlmostEqual(op("thermal_factor","0.2","300","eV","K"),.0004367,places=6)
        with self.assertRaises(ValueError):
            op("discharge_time","12","3","mAh/g","mA/cm²")
        with self.assertRaises(ValueError):
            op("thermal_factor","20","300","J/mol","K")

    def test_scan(self):
        self.assertEqual(p.scan({1:"At 74 mA g− 1 the sample delivered 148 mAh g− 1."})[0]["value"],"2")
        for raw in ("more than 70", "≥70", "70–80","70 mA/g and 80", "70 ± 5"):
            self.assertFalse(p.scan({1:f"At {raw} mA/g capacity was 148 mAh/g."}))

    def test_exponents(self):
        for raw in ("10^-10","10−10","10⁻¹⁰","1 × 10⁻¹⁰","1e-10"):
            self.assertEqual(p._number(raw),"1e-10")

