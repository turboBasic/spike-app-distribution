import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.mask import mask
from shapely.geometry import box, mapping

from portable_geo_spike.geo import MapOptions, create_raster, project_wiesbaden


class GeoTests(unittest.TestCase):
    def test_projected_raster_and_partial_polygon_mask(self):
        x, y = project_wiesbaden()
        self.assertAlmostEqual(x, 445_000, delta=5_000)
        self.assertAlmostEqual(y, 5_545_000, delta=5_000)
        lon, lat = Transformer.from_crs("EPSG:32632", "EPSG:4326", always_xy=True).transform(x, y)
        self.assertLess(abs(lon - 8.2417), 1e-6)
        self.assertLess(abs(lat - 50.0782), 1e-6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "elevation.tif"
            create_raster(path, MapOptions(seed=42))
            with rasterio.open(path) as dataset:
                elevation = dataset.read(1)
                self.assertEqual(dataset.crs.to_string(), "EPSG:32632")
                self.assertEqual(dataset.transform.a, 100)
                self.assertEqual(dataset.transform.e, -100)
                self.assertGreater(float(np.ptp(elevation)), 1)
                self.assertEqual((dataset.width, dataset.height), (128, 128))
                clipped, _ = mask(
                    dataset,
                    [mapping(box(dataset.bounds.left + 200, dataset.bounds.bottom + 200,
                                 dataset.bounds.right - 200, dataset.bounds.top - 200))],
                    crop=True,
                    filled=False,
                )
                self.assertGreater(clipped.count(), 0)
                self.assertLess(clipped.shape[1] * clipped.shape[2], dataset.width * dataset.height)
            self.assertTrue(path.is_file())


if __name__ == "__main__":
    unittest.main()
