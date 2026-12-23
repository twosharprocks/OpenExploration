import unittest
from importlib.util import find_spec as module_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from caveflow.blind_stereo import partition
from caveflow.blind_surface import connected_cells, verify, RULES
from caveflow.blind_check import classify
from caveflow.blind_gain import novelty
from caveflow.__main__ import sha,write


class BlindCheckTests(unittest.TestCase):
    def test_extension_needs_agreement_beyond_both_surfaces(self):
        baseline=np.array([[[.11,.12,.11,.12],[.13,.13,.13,.13]],
                           [[.09,.13,.15,.12],[.14,.14,.14,.14]]])
        delta=np.array([[.02,.04,.07,.02],[0.,0.,0.,0.]])
        result=novelty(delta,baseline,np.array(['confirmed','ambiguous']),np.array([.1,.2]))
        self.assertEqual(result['paired_new'],2)
        self.assertAlmostEqual(result['potential_m2'],.05)
        self.assertEqual(result['action'],'review_topology')
        baseline[0]=.10
        self.assertEqual(novelty(delta,baseline,np.array(['confirmed']*2),np.ones(2))['paired_new'],0)

    def test_one_split_per_photo_even_in_overlap(self):
        names=list('abcdefghijklmnop')
        plan=[dict(id='left',core=names[:8],overlap=names[8:14]),
              dict(id='right',core=names[8:],overlap=names[2:8])]
        hashes={n:n for n in names}
        hashes['b']='a'
        groups,both=partition(plan,['left','right'],dict.fromkeys(names,1),hashes,{'a'})
        self.assertFalse(set(both['A'])&set(both['B']))
        self.assertEqual(set(both['A']+both['B']),set(names)-{'a','b'})
        for g in groups.values():
            self.assertTrue(set(g['A'])<=set(both['A']))

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_shared_edges_inside_one_section_and_cell(self):
        v=np.array([[0.,0,0],[.1,0,0],[0,.1,0],[.1,.1,0],[.2,.2,0],[.3,.1,0]])
        t=np.array([[0,1,2],[2,1,3],[3,4,5]])
        self.assertEqual(connected_cells(v,t,np.array(['s']*3),.4).tolist(),[0,0,1])
        self.assertEqual(len(set(connected_cells(v,t,np.array(['a','b','b']),.4))),3)
        self.assertEqual(len(set(connected_cells(v,t,np.array(['s']*3),.05))),3)

    def test_frozen_evidence_rejects_changed_samples(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            locked=root/'locked'
            locked.mkdir()
            (root/'A').mkdir()
            for p in [root/'selection.json',root/'A/result.json',root/'A/fused.ply',locked/'test.npz']:
                p.write_bytes(b'fixture')
            write(locked/'lock.json',dict(selection=sha(root/'selection.json'),fusion=sha(root/'A/fused.ply'),
                  training=sha(root/'A/result.json'),rules=RULES,files={'test.npz':sha(locked/'test.npz')}))
            verify(root,locked)
            (locked/'test.npz').write_bytes(b'altered')
            with self.assertRaises(ValueError):
                verify(root,locked)

    def test_holdout_gate(self):
        n=RULES['samples']
        d=np.full((3,6,n),.15)
        d[0]=.04
        d[0,1,:n//5]=.16
        d[1,2]=.02
        d[2,3]=.01
        hit=np.zeros((6,n))
        veto=hit.copy()
        veto[4,:n//4]=2
        result=classify(d,hit,veto,np.array([3,3,3,3,3,2]))[0]
        self.assertEqual(result.tolist(),['confirmed','insufficient_support','ambiguous',
                                          'ambiguous','depth_conflict','few_independent_cells'])
        d[0,0,0]=np.nan
        with self.assertRaises(ValueError):
            classify(d,hit,veto,np.full(6,3))
