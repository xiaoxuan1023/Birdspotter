"""Optional native-helper tests: set BIRDSPOTTER_NATIVE to a compiled helper."""
import contextlib
import csv
import gzip
import io
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from birdspotter import REQUIRED, build
from build_fast import build_fast


@unittest.skipUnless(os.environ.get('BIRDSPOTTER_NATIVE'),'Optional native helper not selected')
class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.source=self.root/'input.tsv.gz'

    def tearDown(self):
        self.temp.cleanup()

    def rows(self):
        def row(bird,event,group,date,count='X',complete='1'):
            return dict(zip(REQUIRED,[bird,'Scientific '+bird,count,'US-MI',
                '"Sandy Hook" — 测试','L1','44','-86',date,event,complete,group]),COUNTY='Test',**{'COUNTY CODE':'US-MI-001'})
        return [row('Eagle','S1','G1','2023-06-01'),row('Eagle','S2','G1','2023-05-31'),
                row('Robin','S2','G1','2023-05-31'),row('Robin','S3','','2024-05-01'),
                row('Eagle','S4','','2024-05-01',complete='0'),row('Eagle','S5','','2022-05-01')]

    def write(self,rows):
        with gzip.open(self.source,'wt',newline='') as f:
            writer=csv.DictWriter(f,delimiter='\t',fieldnames=REQUIRED+['COUNTY','COUNTY CODE'])
            writer.writeheader();writer.writerows(rows)

    def test_native_exact_reference(self):
        self.write(self.rows());a=self.root/'native.sqlite';b=self.root/'reference.sqlite'
        with contextlib.redirect_stdout(io.StringIO()):
            ma=build_fast(self.source,a,binary=os.environ['BIRDSPOTTER_NATIVE'])
            mb=build(self.source,b,batch_size=1)
        self.assertEqual(ma['stats'],mb['stats']);self.assertTrue(ma['gzip_verified'])
        ca,cb=sqlite3.connect(a),sqlite3.connect(b)
        try:
            for t in ['birds','hotspots','effort','sightings']:
                cols=len(ca.execute('pragma table_info('+t+')').fetchall())
                sql='SELECT * FROM '+t+' ORDER BY '+','.join(str(i+1) for i in range(cols))
                self.assertEqual(ca.execute(sql).fetchall(),cb.execute(sql).fetchall())
        finally:ca.close();cb.close()

    def test_native_corrupt_gzip_no_publication(self):
        self.write(self.rows());self.source.write_bytes(self.source.read_bytes()[:-5])
        output=self.root/'bad.sqlite'
        with self.assertRaises(subprocess.CalledProcessError):
            build_fast(self.source,output,binary=os.environ['BIRDSPOTTER_NATIVE'])
        self.assertFalse(output.exists())

    def test_native_sample_cutoff_on_incomplete_row(self):
        self.write(self.rows());output=self.root/'sample.sqlite'
        with contextlib.redirect_stdout(io.StringIO()):
            meta=build_fast(self.source,output,limit=5,binary=os.environ['BIRDSPOTTER_NATIVE'])
        self.assertEqual(meta['stats']['rows_read'],5)
        self.assertEqual(meta['stats']['incomplete_rows'],1)
        self.assertTrue(meta['sample']);self.assertFalse(meta['gzip_verified'])
