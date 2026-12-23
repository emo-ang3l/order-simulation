import unittest
from model import Config, run, erlang, workload


class Checks(unittest.TestCase):
    def config(self, **kw):
        return Config(warmup=0,horizon=10,**kw)

    def test_area(self):
        rows = [(0,[2,0,0,0]),(2,[3,0,0,0])]
        stats = run(self.config(gateway=1),rows)
        self.assertAlmostEqual(stats['util4'],50)
        self.assertEqual(stats['q0'],0)
        self.assertEqual(stats['q4'],0)

    def test_gate(self):
        rows = [(0,[5,0,0,0]),(.1,[1,0,0,0])]
        orders = []
        run(self.config(gateway=1),rows,orders=orders)
        self.assertEqual(orders[1]['outcome'],'gateway')

    def test_capacity(self):
        rows = [(i*.01,[0,3,0,0]) for i in range(5)]
        stats = run(self.config(architecture='broker',capacity=1),rows)
        self.assertEqual((stats['success'],stats['maxq']),(4,1))

    def test_drain(self):
        stats = run(self.config(architecture='broker'),[(9,[0,4,0,0])])
        self.assertEqual((stats['accepted'],stats['done'],stats['success']),(1,0,1))

    def test_retry(self):
        orders = []
        run(self.config(),[(i*.01,[0,8,0,0]) for i in range(4)],orders=orders)
        self.assertEqual((orders[3]['retries'],orders[3]['outcome']), (1,'timeout'))

    def test_pair(self):
        self.assertEqual(list(workload(self.config())),list(workload(self.config(architecture='broker'))))

    def test_erlang(self):
        rho,q = erlang(9,.2,3)
        self.assertAlmostEqual(rho,.6)
        self.assertAlmostEqual(q,.5321168)


if __name__ == '__main__':
    unittest.main()

