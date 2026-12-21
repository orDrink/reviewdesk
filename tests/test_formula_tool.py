import unittest
from reviewdesk.formula_tool import solve, scan


class FormulaToolTest(unittest.TestCase):
    def test_energy_units_and_sensitivity(self):
        r = solve("Q × U / m", "Q=3000 mAh\nU=3.6 V\nm=45 g", "Wh/kg", "250")
        self.assertEqual((r["value"], r["difference"], r["error_percent"]), ("240", "-10", "-4"))
        self.assertEqual(r["sensitivity"]["Q"], "2.4")
        self.assertAlmostEqual(float(r["sensitivity"]["m"]), 240/1.01 - 240)

    def test_rate_heat_ratio_and_compound_units(self):
        examples = [("Q/I", "Q=3 mAh cm⁻²\nI=0.5 mA/cm^2", "h", 6),
                    ("I^2*R*t", "I = 2 A\nR=25 mΩ\nt=30 min", "J", 180),
                    ("(b-a)/a", "a=4 mV\nb=3 mV", "%", -25),
                    ("q", "q=1 Ah", "C", 3600), ("1/2", "", "1", .5),
                    ("V", "V=0.5 mL", "cm³", .5)]
        for expr, args, unit, want in examples:
            self.assertEqual(float(solve(expr, args, unit)["value"]), want)
        self.assertNotIn("error_percent", solve("0", "", "A/A", "0"))

    def test_unsafe_and_invalid_expressions(self):
        for expr, args, unit in [("x+y","x=2 A\ny=2 V","W"),("I","I=2 A","s"),
                                 ("1/0","","1"),("2^7","","1"), ("abs(0)","","1"),
                                 ("x","x=3\nx=4","1"), ("1","x=2","1"), ("x","x=1 degC","K"),
                                 ("().__class__","","1"), ("x.y","x=1","1"), ("10^0.5","","1"),
                                 ("x","x=1e9999","1"), ("x","x=1 Ah","h"), ([], "", "1")]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                solve(expr, args, unit)

    def test_scan_only_anchored_pairs(self):
        src = {1:"Battery bank consisting of 120 cells of 2 V each, with a capacity of 1080 Ah.",
               2:"Values were 5 mAh g− 1 and 15 Wh kg-1 under load.",
               3:"Constant current at 2 mA/cm² for a capacity of 3 mAh cm−2."}
        checks = scan(src)
        self.assertEqual([float(r["calculation"]["value"]) for r in checks], [2160, 3, 1.5])
        self.assertIn("整组", checks[0]["assumption_zh"])
        for check in checks:
            self.assertEqual(check["a"]["page"], check["b"]["page"])
        self.assertFalse(scan({1:"The cell delivered over 12 Ah at 3.6 V.",
                               2:"[Page OCR, scan] The results were 1 Ah at 3 V.",
                               3:"Testing at 3 V. A second cell provided 4 Ah."}))

