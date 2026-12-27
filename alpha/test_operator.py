import unittest
from .operator_lab import compile_math,trial

class Operator(unittest.TestCase):
    def test_correction(self):
        from .operator_lab import revise
        old='def operator(x,y,z): return (x*y)+(z/abs(z))'
        self.assertEqual(revise(old,old)['status'],'rejected')
        same='def operator(x,y,z): return x*y*z'
        self.assertEqual(revise(same,same)['status'],'rejected')
        self.assertEqual(revise(old,'def operator(x,y,z): return x*y')['status'],'rejected')
        result=revise(old,'def operator(x,y,z): return x*y*z')
        self.assertEqual(result['status'],'pending_human_review')
        self.assertFalse(result['promoted'])

    def test_scalar(self):
        code='def operator(x, y, z):\n    return (x-y)*abs(z)'
        check=trial(code)
        self.assertEqual(check['status'],'pending_human_review')
        self.assertFalse(check['promoted'])
        self.assertGreater(check['cases'],10)

    def test_fail_closed(self):
        for expr in ['x / (y-y)','x+y+z','x.__class__','f(x)','x[0]','x and z','x+2', 'x']:
            code='def operator(x,y,z):\n    return '+expr
            with self.subTest(expr=expr):
                if expr=='x / (y-y)': self.assertNotEqual(trial(code)['status'],'pending_human_review')
                elif expr=='x+y+z':self.assertEqual(trial(code)['status'],'pending_human_review')
                else:self.assertEqual(trial(code)['status'],'rejected')
        for code in ['import sys','def operator(x,y,z):\n x=0\n return x+y','@f\ndef operator(x,y,z): return x+y']:
            with self.assertRaises(ValueError):compile_math(code)
